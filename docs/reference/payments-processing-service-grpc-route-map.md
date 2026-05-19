# payments-processing-service — gRPC Route Map

```
MFD DB ──CDC/Kafka──► payments-processing-service ──gRPC──► accounting-service ──► React MFEs
                              │                    └─gRPC──► fiscal-document-service
                              └──Kafka outbox──────────────► accounting-service
```

**One-liner:** MFD's database feeds CDC events into payments-processing-service, which rebuilds payment aggregates and serves them over gRPC to accounting-service (primary) and fiscal-document-service, while also publishing domain events via Kafka back to accounting-service.

## Architecture Diagram

```plantuml
@startuml
'https://plantuml.com/component-diagram

skinparam componentStyle rectangle
skinparam defaultFontSize 11
skinparam noteFontSize 10
skinparam arrowThickness 1.5
skinparam roundcorner 8

title payments-processing-service — Integration Map

' --- Data Sources ---

database "MFD Database\n(a_htl_booking_payments)" as mfddb #lightyellow

' --- Kafka Topics ---

queue "CDC Topic\n{island}.cdc.mfd.acessa\n.a_htl_booking_payments" as cdc_topic #lightyellow
queue "Domain Events Topic\n{island}.service.mfd\n.events.payments" as domain_topic #lightyellow

' --- Core Service ---

package "payments-processing-service" as pps #lightblue {
    component "PaymentsCdcConsumer" as consumer
    database "event_store" as es
    component "AggregateBuilder" as agg
    component "PaymentGrpcService" as grpc
    database "outbox" as outbox
    component "OutboxScheduler" as outbox_job

    consumer --> es : store CDC events
    es --> agg : replay events
    agg --> grpc : serve aggregates
    agg --> outbox : write domain events
    outbox --> outbox_job : poll & publish
}

' --- Upstream Dependency ---

component "payments-configuration-service" as pcs #lightyellow
grpc ..> pcs : gRPC\nGetDefaultTitle

' --- Downstream: accounting-service ---

package "accounting-service" as acct #lightgreen {
    component "TransactionStateListener" as tsl
    component "DepositService" as ds
    component "FolioForeignCurrencyService" as ffcs
    component "FolioPaymentDetailsService" as fpds
    component "UpdateDescriptionScript" as uds
    component "ExtendedTransactionToResponseConverter" as etrc
    component "MfdPublicApiTransactionService" as mpats
    component "PaymentActionsService" as pas
    component "Domain Event Listener" as del
}

' --- Downstream: fiscal-document-service ---

component "fiscal-document-service" as fds #lightyellow

' --- Frontend ---

component "React MFEs\n(mfd-folio, mfd-payments)" as mfe #lightyellow
component "PHP Monolith (mfd)" as mfd #lightyellow

' --- Data Flow: CDC ---

mfddb --> cdc_topic : CDC
cdc_topic --> consumer : Kafka consume

' --- Data Flow: gRPC (GetPayment) ---

tsl --> grpc : GetPayment\n(1000ms)
ds --> grpc : GetPayment\n(1000ms)
ffcs --> grpc : GetPayment\n(1000ms)
fpds --> grpc : GetPayment\n(1000ms)
uds --> grpc : GetPayment\n(1000ms)

' --- Data Flow: gRPC (GetPayments) ---

etrc --> grpc : GetPayments\n(2000ms)
mpats --> grpc : GetPayments\n(2000ms)

' --- Data Flow: gRPC (GetPaymentsActions) ---

pas --> grpc : GetPaymentsActions\n(1000ms)

' --- Data Flow: fiscal-document-service ---

fds --> grpc : gRPC\n(stub wired)

' --- Data Flow: Kafka Outbox ---

outbox_job --> domain_topic : publish PaymentEvent
domain_topic --> del : Kafka consume

' --- Frontend chain ---

mfe --> mfd : REST
mfd --> acct : REST / gRPC

note bottom of grpc
  3 routes exposed:
  - GetPayment (single)
  - GetPayments (batch)
  - GetPaymentsActions
end note

note bottom of mfd
  Does NOT call
  payments-processing-service
  directly. PHP client exists
  but is unused.
end note

@enduml
```

## Summary

`payments-processing-service` is a Spring Boot microservice that rebuilds payment state from CDC events using event sourcing. It exposes three gRPC routes — `GetPayment`, `GetPayments`, and `GetPaymentsActions` — all under the `cloudbeds.payment.v1.PaymentService` package. The primary consumer is `accounting-service`, which calls all three routes from eight call sites across transaction listeners, folio services, deposit handling, and the public API layer. `fiscal-document-service` also has the gRPC stub wired but is a lighter consumer. The MFD PHP monolith does not call this service directly — the generated PHP client exists in `vendor/cloudbeds/protos-php` but is unused. Frontend MFEs reach payment data indirectly through REST calls to MFD or accounting-service, which proxy to gRPC behind the scenes. In addition to gRPC, the service publishes domain events to Kafka via an outbox pattern, consumed downstream by accounting-service.

This document maps each route to its callers (with file paths and purpose), shows the end-to-end data flow, and provides calling examples in Java, PHP, and TypeScript.

---

## Service Identity

| | |
|---|---|
| **Service** | `payments-processing-service` |
| **gRPC Package** | `cloudbeds.payment.v1.PaymentService` |
| **Implementation** | `src/main/java/com/cloudbeds/payment/server/grpc/v1/PaymentGrpcService.java` |
| **Staging Host** | `payments-processing-service.us1.cloudbeds-stage.com:443` |

---

## Route → Caller Map

### `GetPayment`

Single payment lookup by property ID + payment/refund/capture ID.

```
React MFE (mfd-folio, mfd-payments)
  │  REST / Module Federation
  ▼
PHP Monolith (mfd)
  │  ── does NOT call payments-processing-service directly ──
  │  REST or internal call
  ▼
accounting-service
  │
  ├─► TransactionStateListener.java
  │     └─ listens for transaction state changes, fetches payment to sync status
  │
  ├─► DepositService.java
  │     └─ fetches payment details when processing deposits
  │
  ├─► FolioForeignCurrencyService.java
  │     └─ retrieves payment for foreign currency conversion context
  │
  ├─► FolioPaymentDetailsService.java
  │     └─ retrieves payment details for folio line items
  │
  └─► UpdateDescriptionScript.java
        └─ one-off script to backfill payment descriptions
  │
  │  gRPC (1000ms deadline)
  ▼
payments-processing-service ── PaymentGrpcService.getPayment() :44
  │
  └─► Rebuilds aggregate from event store, returns Payment or UnreferencedRefund
```

```
fiscal-document-service
  │  gRPC (stub wired, specific call sites unconfirmed)
  ▼
payments-processing-service ── PaymentGrpcService.getPayment() :44
```

---

### `GetPayments`

Batch payment lookup by property ID + list of payment IDs.

```
accounting-service
  │
  ├─► ExtendedTransactionToResponseConverter.java
  │     └─ enriches transaction list responses with payment data (card brand, status, etc.)
  │
  └─► MfdPublicApiTransactionService.java
        └─ serves the public API transaction endpoint, attaches payment info
  │
  │  gRPC (2000ms deadline — longer for batch)
  ▼
payments-processing-service ── PaymentGrpcService.getPayments() :73
```

> **Note:** `GetPayments` is NOT in the generated PHP client (`protos-php`). It was added to the Java service after the last PHP proto publish.

---

### `GetPaymentsActions`

Returns available actions (refund, void, cancel) for a set of payments.

```
accounting-service
  │
  └─► PaymentActionsService.getPaymentActionsMap()
        └─ filters transactions to PAYMENT group, fetches actions, returns PaymentActionsMap
        └─ used by folio UI to show/hide refund & void buttons
  │
  │  gRPC (1000ms deadline)
  ▼
payments-processing-service ── PaymentGrpcService.getPaymentsActions() :121
```

---

## Full Data Flow (end to end)

```
┌──────────────────────────────────────────────────────────────────────┐
│                        DATA IN                                       │
│                                                                      │
│  MFD DB (a_htl_booking_payments)                                     │
│    │  CDC via Kafka                                                  │
│    │  topic: {island}.cdc.mfd.acessa.a_htl_booking_payments          │
│    ▼                                                                 │
│  payments-processing-service                                         │
│    │  Event sourcing: CDC events → event_store → aggregate rebuild   │
│    │  Outbox: domain events → outbox table → Kafka                   │
│    │                                                                 │
├──────────────────────────────────────────────────────────────────────┤
│                        DATA OUT                                      │
│                                                                      │
│  ┌─ gRPC routes ──────────────────────────────────────────────────┐  │
│  │  GetPayment ─────────► accounting-service (5 call sites)       │  │
│  │                    └──► fiscal-document-service                 │  │
│  │  GetPayments ────────► accounting-service (2 call sites)       │  │
│  │  GetPaymentsActions ─► accounting-service (1 call site)        │  │
│  └────────────────────────────────────────────────────────────────┘  │
│                                                                      │
│  ┌─ Kafka outbox ─────────────────────────────────────────────────┐  │
│  │  topic: {island}.service.mfd.events.payments                   │  │
│  │  message: PaymentEvent (protobuf)                              │  │
│  │  consumer: accounting-service (domain event listener)          │  │
│  └────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
```

---

## How to Call Each Route — By Language

### Java (current pattern — used by accounting-service)

Uses the generated blocking stub from `PaymentServiceGrpc`. This is how all existing callers work.

```java
// 1. Create a channel (typically done once in a factory bean)
ManagedChannel channel = ManagedChannelBuilder
    .forAddress("payments-processing-service.us1.cloudbeds-stage.com", 443)
    .useTransportSecurity()
    .build();

// 2. Create the blocking stub
PaymentServiceGrpc.PaymentServiceBlockingStub stub =
    PaymentServiceGrpc.newBlockingStub(channel);

// 3a. GetPayment
GetPaymentResponse payment = stub
    .withDeadlineAfter(1000, TimeUnit.MILLISECONDS)
    .getPayment(GetPaymentRequest.newBuilder()
        .setPropertyId(12345L)
        .setPaymentId(67890L)
        .build());

// 3b. GetPayments (batch)
GetPaymentsResponse payments = stub
    .withDeadlineAfter(2000, TimeUnit.MILLISECONDS)
    .getPayments(GetPaymentsRequest.newBuilder()
        .setPropertyId(12345L)
        .addAllPaymentIds(List.of(111L, 222L, 333L))
        .build());

// 3c. GetPaymentsActions
GetPaymentsActionsResponse actions = stub
    .withDeadlineAfter(1000, TimeUnit.MILLISECONDS)
    .getPaymentsActions(GetPaymentsActionsRequest.newBuilder()
        .setPropertyId(12345L)
        .addAllPaymentIds(List.of(111L, 222L))
        .build());
```

### PHP (generated client exists but is unused in MFD)

Uses the `cloudbeds/protos-php` Composer package. The client class exists at `Payment\V1\PaymentServiceClient`.

```php
use Cloudbeds\Protos\Payment\V1\PaymentServiceClient;
use Cloudbeds\Protos\Payment\V1\GetPaymentRequest;
use Cloudbeds\Protos\Payment\V1\GetPaymentsActionsRequest;

// 1. Create the client
$client = new PaymentServiceClient(
    'payments-processing-service.us1.cloudbeds-stage.com:443',
    ['credentials' => \Grpc\ChannelCredentials::createSsl()]
);

// 2a. GetPayment
$request = new GetPaymentRequest();
$request->setPropertyId(12345);
$request->setPaymentId(67890);

[$response, $status] = $client->GetPayment($request)->wait();
if ($status->code !== \Grpc\STATUS_OK) {
    throw new \RuntimeException("gRPC error: {$status->details}");
}

// 2b. GetPaymentsActions
$request = new GetPaymentsActionsRequest();
$request->setPropertyId(12345);
$request->setPaymentIds([111, 222]);

[$response, $status] = $client->GetPaymentsActions($request)->wait();
```

> **Note:** `GetPayments` (batch) has no PHP stub — the proto hasn't been republished since that route was added.

### Frontend JavaScript / TypeScript

Browsers cannot speak native gRPC. Three options, from most practical to least:

**Option A: Call through the existing REST chain (what happens today)**

The frontend never touches payments-processing-service. It calls MFD or accounting-service REST endpoints, which proxy to gRPC internally.

```typescript
// This is what actually happens — no gRPC awareness needed
const response = await fetch(`/api/v2/transactions?propertyId=${propertyId}`, {
  headers: { Authorization: `Bearer ${token}` },
});
// accounting-service calls payments-processing-service behind the scenes
```

**Option B: gRPC-Web (requires Envoy proxy in front of the service)**

```typescript
import { PaymentServiceClient } from './generated/payment_grpc_web_pb';
import { GetPaymentRequest } from './generated/payment_pb';

const client = new PaymentServiceClient('https://grpc-web.example.com');

// GetPayment
const request = new GetPaymentRequest();
request.setPropertyId(12345);
request.setPaymentId(67890);

client.getPayment(request, {}, (err, response) => {
  if (err) throw err;
  const payment = response.getPayment();
  console.log(payment.toObject());
});
```

**Option C: Connect-Web from Buf (no proxy needed, supports JSON)**

```typescript
import { createClient } from '@connectrpc/connect-web';
import { createGrpcWebTransport } from '@connectrpc/connect-web';
import { PaymentService } from './generated/payment_connect';

const transport = createGrpcWebTransport({
  baseUrl: 'https://payments-processing-service.example.com',
});
const client = createClient(PaymentService, transport);

// GetPayment — feels like a normal async call
const response = await client.getPayment({
  propertyId: 12345n,
  paymentId: 67890n,
});

// GetPaymentsActions
const actions = await client.getPaymentsActions({
  propertyId: 12345n,
  paymentIds: [111n, 222n],
});
```

---

## Quick Reference

| Route | Proto Path | Callers | Deadline |
|---|---|---|---|
| `GetPayment` | `cloudbeds.payment.v1.PaymentService/GetPayment` | accounting-service (5), fiscal-document-service | 1000ms |
| `GetPayments` | `cloudbeds.payment.v1.PaymentService/GetPayments` | accounting-service (2) | 2000ms |
| `GetPaymentsActions` | `cloudbeds.payment.v1.PaymentService/GetPaymentsActions` | accounting-service (1) | 1000ms |

| Language | Package / Dependency | Status |
|---|---|---|
| Java | `com.cloudbeds.payment.v1.PaymentServiceGrpc` (generated from proto) | Active — all 3 routes |
| PHP | `cloudbeds/protos-php` -> `Payment\V1\PaymentServiceClient` | Installed, unused — missing `GetPayments` |
| JS/TS | N/A — no direct access; goes through REST -> accounting-service -> gRPC | Indirect only |
