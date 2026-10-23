# Glossary

Cloudbeds / MFD terms and acronyms. Seeded from the Confluence [ONBOARD Glossary](https://cloudbeds.atlassian.net/wiki/spaces/ONBOARD/pages/3242000525/Glossary) (snapshot 2026-10-17) plus local additions. Search it with `/aiw:glossary-search <term>`; add a missing term with `/aiw:glossary-add`.

## Definitions

### 3D Secure (3DS)

A security protocol designed to add an extra authentication layer for online credit and debit card transactions. Primary purpose: reduce the risk of unauthorized CNP transactions. Works by adding a step in the online payment process. One of the methods that can be used to achieve SCA compliance.

### Accessa

Main MFD monolith code repository. Essentially contains the main hotel application (although it’s being slowly migrated away from into a microservice architecture). [Link to repo](https://bitbucket.org/cloudbeds/accessa/src/master/).

### Accounts Receivable (AR)

[WIP on the Confluence page — no definition yet.]

### Add-ons (Cloudbeds)

Extra (non-lodging) products a guest can opt to add to the base lodging purchase ([Link to official Cloudbeds guide to add-on creation](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/360004338693-Create-Add-Ons)). Example add-ons a lodging business might offer: a massage, a restaurant booking, a wine tasting class, access to a spa, etc.

### Adshotel

Client advertising component of Cloudbeds. Used to provide ad & marketing integrations for CB’s clients. [See main Adshotel repo for more info](https://github.com/adshotel/platform). Uses PHP, Zend, and MySQL.

### Adyen

[WIP on the Confluence page — no definition yet.]

### Agoda

Online travel agency (OTA) mostly catering to Asia-Pacific (APAC) consumers. It facilitates reservations for [lodging](https://en.wikipedia.org/wiki/Lodging), flights, ground transportation, and activities.

### Allotment

[WIP on the Confluence page — no definition yet.]

### Amplify

A digital marketing service that aims to boost a customer's online presence across key digital marketing channels. In the context of CB, it’s an add-on to the Cloudbeds platform packages for selected existing customers, and it provides multi-channel digital marketing campaigns across websites, metasearch, search engine marketing, and business listings (Listings Management). Together, this is intended to keep properties relevant throughout the entire guest experience, to stay competitive, and to win more bookings.

### APAC

Asia-Pacific. In a geographical context, it’s a specific region of the world adjoining the Western Pacific ocean. But it’s used slightly differently in Cloudbeds, with the term referring to a specific business region that has some loose overlap with the geographical APAC region.

### APM (Alternative Payment Methods)

Anything that’s _not_ a traditional card (Visa/Mastercard/Amex), e.g. wallets (Apple Pay, Google Pay), BNPL, vouchers, bank transfers, etc.

### ArgoCD

A continuous delivery tool for Kubernetes that’s designed to follow GitOps principles (i.e. the infrastructure is expressed in config files in the codebase, instead of manually provisioned). Handles application definitions, configurations, environments, application deployment, and lifecycle management (among other things) for Kubernetes applications. See [official ArgoCD website](https://argo-cd.readthedocs.io/en/stable/) for more info, and our ArgoCD implementation git repo ([argocd-payment](https://github.com/cloudbeds/argocd-payment)) to see its usage at Cloudbeds.

### ARI

Availability, Rates, and Inventory. These are the only 3 things Cloudbeds PMS (channel manager) sends to the channels.

### ARIUpdate

[WIP on the Confluence page — no definition yet.]

### ARR

Annual Recurring Revenue. Basically the predictable, recurrent yearly income from subscriptions.

### Attach rates

\# of units of a secondary product/service sold as a direct or implied consequence of the sale of a primary product/service. Example: number of video games sold per console sold.

### Availability matrix

[Tool provided by Cloudbeds](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/221693948-Base-Rates-and-Availability-Matrix-Availability-Matrix-Overview) for viewing and editing rates, availability and settings. This feature allows you to visually update inventory for a single day or an entire date range, as well as create room blocks for specific date ranges. Organizations are able to update multiple room types and rates from different properties in a single page in the Availability Matrix (with the [Multiproperty Availability Matrix](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/11229207852315-Multiproperty-Availability-Matrix)).

### AWS Performance Insights

Cloudbeds' database performance monitoring tool. Used for identifying database slowdowns (before a customer notices), issuing alerts if database usage is unsafely spiking, identifying long-term performance trends, optimizing database performance, and tracking updates and patches for databases.

### Base rate

Otherwise known as the “best available rate.” Effectively the rate for renting a room before any add-ons, etc. have been applied to it. [Question: does base rate include discounts? I don’t think so, but it’s worth confirming. Reason: this would conflict with the official “best available rate” definition]

### BE

Acronym for “backend” (aka the server).

### BENG

Jira project key for the Booking Engine squad. For more info, see Booking Engine.

### Best available rate

See base rate.

### BET (Back-End Template)

The legacy MyFrontDesk frontend module pattern, seen as the `bet` prefix in mfd-core.

### Big rocks

Major initiatives that will have a positive impact on the overall organization (i.e. across Cloudbeds). Examples: growing the company’s market share, adding smart contracts, etc.

### Billing portal (BP)

Location to access your billing Information. Manages the charges and subscription payments, as well as invoicing and feature/package relations and enablement. BP is the source of truth for the features that a hotel is currently allowed to use. Uses PHP, CodeIgniter, Angular, and MySQL. For further information, see [GCB’s official guide on how to get to it](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/218449288-Cloudbeds-Billing-Portal-How-to-access), along with [the main repo](https://bitbucket.org/cloudbeds/billing_portal/).

### BIN (credit cards)

[WIP on the Confluence page — no definition yet.] See also: **IIN**.

### BNPL

Acronym for “Buy Now, Pay Later.” A form of short-term financing that allows consumers to make purchases immediately, then pay for them at a later date. Often involves the use of payment installment plans (e.g. “10 easy payments of $30.99!”).

### Booking channels

Platforms (either online or offline) through which a lodging business can accept reservations. These can also be known as distribution channels, and are crucial for ensuring lodging businesses maintain a healthy occupancy rate and revenue stream. Examples of booking channels: a lodging business’s own website, OTAs like [booking.com](http://booking.com) and Expedia, metasearch sites like Google Hotels, traditional (offline) travel agencies, global distribution systems (GDS), and more.

### Booking engine (BE)

In short, an engine for lodging businesses to book guests directly through their own channels (e.g. the lodging business’s website), without invoking third parties.

More specifically: a platform used by lodging businesses (hotels/motels/hostels/etc) to capture direct bookings anywhere a guest might be online. Optimizes your lodging business website to capture as many direct bookings as possible. Offers real-time availability, secure payment processing, and instant confirmations, and (relatedly) makes it easy for guests to check room availability, rates, and different room types. If you’re booking a hotel room right on the hotel website, you’re using a booking engine.

Effectively acts as a direct bridge between potential guests and your property, facilitating a seamless booking experience without the need for third-party intervention via online travel agencies (OTAs), GDSs, travel agents, or online marketplaces. Offers [secure payment processing](https://www.cloudbeds.com/articles/integrated-hotel-payment-system/) and instant confirmations. Can be customized to fit your brand, cater to international audiences with multi-language and currency options, and offer add-ons or upsells to help you increase revenue.

[Cloudbeds' official Booking Engine doc](https://www.cloudbeds.com/articles/hotel-booking-engine-guide/) for more info.

### Cancel for any reason (CFAR)

Allows guests to cancel their hotel reservations for any reason and receive a refund for the covered amount.

- **Provider:** Hopper / HTS (Hopper Technology Solutions). HTS is the Merchant of Record for the CFAR fee: it charges the guest's card directly and the fee never appears on the property folio. Cloudbeds earns a commission.
- **Guest flow:** the offer appears on the BEng guest-info page ("Yes, make my booking refundable"), priced per reservation by HTS via `POST /external-offers/v1/offers`. On cancellation HTS refunds the guest directly; the hotel keeps what it already collected. Guests must cancel before the CFAR deadline (e.g. 48h before check-in) for the coverage to apply; after that the property's normal policy applies.
- **Rollout:** piloted 2025, gradually enabled through Q1 2026; since 2026-03-16 new properties with a connected payment gateway are auto-enabled. Property-level toggle in Booking Engine settings › Payment (BENG-3566) with change-log tracking (BENG-3567). Slack: `#rollout_cancel_for_any_reason`.
- **LD flags:** `feature.booking-engine.enable-toggle-for-cfar`, `feature.booking-engine.external-offers-enabled`.
- **Code touchpoints:** `bookingengine-front` (`isCfarInCart()` → `isCfar` prop on `PaymentElement`), `payment-sdk` (sends `is_cfar` to `/v2/settings`), MFD `SettingsV2Mapper` (forces billing first/last name mandatory and CVV required when `is_cfar` is true).
- **References:** Confluence "Cancel for Any Reason (CFAR)" (space AD, page 4049535028; stage/prod test properties and test card); local notes in `docs/investigations/cfar-billing-fields-not-showing.md`.

### Card-not-present (CNP) transaction

Payment method where the transaction takes place online [*], over the phone, or via postal order, in which the cardholder does not present the physical card to the business at the time of the payment. [Relevant page in Stripe docs](https://stripe.com/en-ca/resources/more/card-present-vs-card-not-present-transactions).

Exceptions: Apple Pay and Google Pay transactions. These are also considered Card Present transactions even though they’re not processed physically at the property, because of the strong security validation on those wallets.

### Cash drawer

Manages your cash transactions (essentially acts as if it’s the “physical drawer” at a reception desk). Note that it is ONLY used for payments in cash (payments with credit cards, etc won’t be included in the cash drawer. Allows you to track and control your transactions with very few steps. See [page on Cash drawers in the official docs](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/217995958-Cash-Drawer-Everything-you-need-to-know) for more info.

### CB

Acronym for Cloudbeds (direct reference to this company - there’s no other definition of “Cloudbeds” internally).

_Note: can also stand for “callback” in a Javascript or Typescript context, but to avoid confusion, refrain from using this._

### CC

Acronym for “credit card.”

### Channel distribution

Myallocator (MA) feature that allows properties to connect to various channels and distribute their inventory. It is important to enable channel distribution for customers at the time of go-live, to allow for channel connections and ensure proper functionality. Handles the ARI (availability, rates, and info) updates between OTAs (online travel agencies) and PMSs (property management systems).

Integrates into non-CB PMSs as well (note that in April 2024 we stopped selling it as standalone to new customers, but we still have several customers connected to other PMSs).

### Channel manager

System that lets a lodging business (hotel/hostel/etc.) simultaneously list room inventory on all connected booking channels at the same time. Aimed at preventing double-bookings.

i.e. when a reservation is made, the channel manager updates on all connected booking channels (e.g. websites like Expedia). For example, when a room is booked on [booking.com](http://booking.com), the channel manager will send this data to your PMS, and also update your inventory across your other connected channels e.g. Expedia, Agoda. Page for associated squad: https://cloudbeds.atlassian.net/wiki/spaces/ONBOARD/pages/2738847745.

Retired name for the project: myallocator.

Jira project name for the squad: MYAL (but also can be referred to as MA).

### Channels (related to hotels & booking)

See Booking channels.

### Chargeback

When a payment card issuer returns funds to the account due to a disputed charge.

### CI (php)

[CodeIgniter](https://www.codeigniter.com/) - one of the primary web frameworks used in Accessa. [Link to docs](https://codeigniter.com/userguide3/index.html). (Note: a bit confusing, since it can also stand for “continuous integration”).

### CICD (or CI/CD)

Continuous integration and continuous delivery/deployment. Continuous integration (CI) refers to the practice of automatically and frequently integrating code changes into a shared source code repository. Continuous delivery and/or deployment (CD) is a 2 part process that refers to the integration, testing, and delivery of code changes. Continuous delivery stops short of automatic deployment; whereas continuous deployment automatically releases updates into the production environment.

### Closeout

When a hotel stops selling their inventory on selected channels for a specific period of time.

### Cloudbeds Companion App / Cloudbeds app

Mobile app developed by Cloudbeds ([see link](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/21011188971035-Cloudbeds-App-Overview)) to allow users to perform common front desk actions from anywhere (in particular when they’re performing simple quick actions), instead of being tethered to a desktop or trying to use a mobile web browser. Partial list of functionalities:

- Dashboard showing reservation activity for today & tomorrow
- View all arrivals, departures, and in-house stays for today and tomorrow
- Ability to assign rooms
- Ability to check guests in and out.
- Add notes about any guest or reservation
- Quickly search for individual guests and reservations
- Dashboard showing the real-time occupancy rate meter
- Assign housekeepers to accommodations
- Get housekeeping view of room status and condition
- Add payments for full balance due on a reservation (via Tap to Pay).

### Cloudbeds Payments (CBPay)

Fully integrated all-in-one solution for providing eCommerce and card-present transactions in a single service ([Relevant help doc](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/360057382053-Cloudbeds-Payments-Everything-you-need-to-know)). Can include [a physical terminal](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/1260803682969-Cloudbeds-Payments-Terminals-Overview) that’s fully integrated with the Cloudbeds platform (which customers can order and use), allowing guests to tap, dip, chip, and swipe all major credit cards (Via, Mastercard, American Express, Discover). Basically acts as a whitelabel from trusted partners (including Stripe) operating under the hood.

CBPay is highly profitable for Cloudbeds: as of 2024-05, it’s available in 38 countries, and expanding to more. CB is also currently offboarding customers (~200 in total) from Adyen into Stripe, and working on an integration of CBPay with dLocal in order to facilitate entering the APAC-Thai market, followed by the LATAM-Brazil market. ETA for dLocal pilot is July 2024.

### Co-badged cards (co-branded cards)

Financial products that are offered jointly by a [credit card issuer](https://stripe.com/en-ca/resources/more/issuing-banks) and a non-financial business, typically a retailer or service provider. These cards reward cardholders with benefits and incentives related to the non-financial business's products and services. See [Stripe info page](https://stripe.com/en-ca/resources/more/what-are-co-branded-credit-cards) for more info.

### Conventional commits

A mechanism for automatically bumping the package version of a git repository, based on the git commit message given ([Link to official page](http://conventionalcommits.org/en/v1.0.0/#summary)). Used in (for example) Cloudbeds' [mfd-nextgen-components](https://github.com/cloudbeds/mfd-nextgen-components) git repository.

### Courtesy hold

Hold a unit temporarily for a short-term “maybe” guest (e.g. a guest that isn’t sure if they can get PTO). If they don’t get back, it gets released automatically. If they do get back and confirmed, it can easily be converted into a reservation.

### CRM (cloudbeds)

An internal tool used exclusively by Cloudbeds' staff, for gathering information across the entire system (Note: CRM stands for “Customer Relationship Management”). Does a multitude of administrative functions, but the following are 5 of the most commonly used:

- Property Search
- Organization Search
- User Search
- Reservation Search
- Auth into property as Admin (via reservation or property search)

Found at [wwwcrm.cloudbeds.com/crm](https://wwwcrm.cloudbeds.com/crm), or if you’re running docker containers from `myfrontdesk-docker-local`, on your local machine at [wwwcrm.cloudbeds-local.com/crm](https://wwwcrm.cloudbeds-local.com/crm). See https://cloudbeds.atlassian.net/wiki/spaces/AD/pages/2781216784 for more general information, and also https://cloudbeds.atlassian.net/wiki/spaces/INT/pages/2874900574 if you’re doing development work on it.

### CrowdIn

Platform to help internationalize Cloudbeds' apps by providing expert translations for a wide range of languages. See https://cloudbeds.atlassian.net/wiki/spaces/DEV/pages/492371969 for more info.

### Dashboard Reservations

See Direct Reservations.

### Data Insights Report Builder

Cloudbeds tool to provide reports on data an organization stores in Cloudbeds, by gathering data through the Data Insights API (a single interface for accessing and utilizing all of the data from your property), building an automation around the data, then generating a report from it. [Relevant github repo](https://github.com/cloudbeds/di-tech-blog-italian-reports).

### Datadog

Our primary monitoring tool. It does several things:

1. Defines KPIs like response time, uptime, error rate, and server load.
2. Provides customized dashboards displaying real-time monitoring data, which lets us get insights on system performance, identify issues, and optimize our systems.
3. Configures alerts that notify us in real-time if a KPI exceeds a threshold (e.g. excessively high response time)
4. Helps identifies unusual behaviour in our systems, so we can address it before customers are impacted (anomaly detection).

A replacement tool for Grafana (which is now considered legacy / deprecated).

Note that it only contains logs for the past 15 days, so if we need to investigate older logs, we need to rehydrate them and pay extra for that. As such, we don't do it unless dealing with a critical case.

### DataStax

[WIP - see https://cloudbeds.atlassian.net/wiki/spaces/AD/pages/1525416583 for more info]

### Detokenization

The inverse of tokenization. Detokenization restores a token to its original form (i.e. converts it back into CC info) by extracting complete card details securely from the token vault.

### Direct Reservations

When you create a reservation directly in the Cloudbeds PMS - e.g. by going to the dashboard and selecting “Create new reservation.”

### dLocal

Comprehensive platform for managing international/cross-border transactions online, and ensuring they’re secure (e.g. by encrypting all messages) and seamless (e.g. by providing things like built-in multicurrency support). Has a particular focus on emerging markets (i.e. developing countries).

Upcoming CBPay partner (under the hood), beginning with Thailand, then Brazil. Further expansion into APAC and LATAM markets will most likely be via dLocal. See [dLocal website landing page](https://www.dlocal.com/our-solution/payins/landing/) for more info.

Example DLocal payment processor account ID: `AC-3bf71b9e-5a95-4521-aca2…`

### Event Notification Service (ENS)

The ENS API lets you receive notifications when certain events occur on Salesforce. For example, you can be notified when customers request password resets, get order confirmations, log in using two-factor authentication, etc.

Example: Northern Trail Outfitters (NTO), requests that Marketing Cloud Engagement send an online order confirmation email to a customer. The customer’s email address isn’t valid, so the ENS immediately notifies NTO that the order confirmation bounced. NTO’s system then responds by sending the customer the order confirmation via SMS instead.

### FE

Acronym for “frontend” (the web client).

### Feature Flag (FF)

Can be activated and deactivated to turn features in the application on and off. Handled by LaunchDarkly. To modify backend flags, change the `.local-feature-flags.json` file (or create one - in a directory containing a `.local-feature-flags.json.example` file e.g. the accessa root directory). To modify them on the frontend, use the Myfrontdesk Developer Tools plugin.

### Figma

Tool for collaborative user interface design. Commonly used at Cloudbeds, in particular by employees working on UX. [See Figma website for more info](https://www.figma.com/).

### Folio (FOL) [at Cloudbeds]

Refers to the itemized record of charges and payments associated with a guest's stay or transaction. Also a team that handles a set of accounting related functionalities, including:

- Balance due and totals calculations
- House account
- Invoice generation
- POS integrations

### FS

Acronym for full-stack.

### General availability (GA/-ga)

In a deployment context, GA stands for “general availability,” which refers to a deployment target that makes something available everywhere. Note: In an data collection and analysis context, it stands for “Google Analytics” (less common at Cloudbeds).

- Note that `prod-ga` is an old cluster. It was the first we had. We plan to eliminate it in the near future (as of 2025-10).
- We plan on moving everything to prod-us, prod-us1, prod-us2.
- `prod-us` is for global services that don’t have islands (authentication service is a good example).

### GHS

Google Hotel Search. Part of Google Hotels: a search and booking platform that integrates with Google’s search engine, allowing potential guests to find hotel listings directly through Google Search and Maps.

### GitOps

Operational framework & philosophy that takes DevOps best practices for app development (e.g. version control, collaboration, compliance, CI/CD), and applies them to infrastructure automation. Operations teams using GitOps store config files as code (“infrastructure as code”) in a git repository, which generates the same infrastructure environment every time it’s deployed (similar to how app source code generates the same binaries every time it’s built). This is used to automate the process of provisioning infrastructure (especially modern cloud infrastructure), instead of using error-prone and time-consuming manual steps (as is/was common when working with cloud providers like AWS & Azure).

Note that it’s _not_ a library or tool - it’s a series of practices and a development approach. Example GitOps practice: putting infrastructure config files in the same git repo as the application that uses it. [See “What is GitOps” Gitlab page for more info](https://about.gitlab.com/topics/gitops/).

### Global distribution system (GDS)

Digital system owned or operated by a company that enables transactions between travel industry service providers: mainly airlines, hotels, car rental companies, and travel agencies. Mainly uses _real-time inventory_ (e.g. number of hotel rooms available, number of flight seats available, or number of cars available) from the service providers. Note: different from a computer reservation system, which is a reservation system used by the service providers themselves.

### Grafana

Metric visualization tool prior to Datadog. Now considered a legacy integration.

### gRPC

A cross-platform framework for remote procedure calls. [Link to official site](https://grpc.io/).

### Guest experience (GX)

The overall impression and satisfaction that a guest has during their interactions with a hospitality brand or establishment / lodging business. It’s also how we refer to some functionalities related to our messaging product (Whistle).

### Guilds

Informal, self-organizing, horizontal groups that anyone in the organization can join. Based around specific areas of development, such as backend architecture, frontend development, data intelligence, or security. Guilds stay in touch via Slack channels and informal meetings. One of the 3 major organizational structures in Cloudbeds engineering (along with tribes and squads).

### House Accounts (Cloudbeds)

Allows you to create one or multiple accounts to register transactions for items that are not connected to any specific room, guest, or reservation (e.g. walk-in guests consumption). See [House Accounts - Everything you need to know](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/217996428-House-Accounts-Everything-you-need-to-know) for more info.

Example scenario: There's a bar at your property that is open to both guests and non-guests. When someone orders an item that can’t be added to a reservation, or the item is ordered by a person who isn't staying in your hotel, you can add the item to a House Account.

### IBE

[WIP on the Confluence page — no definition yet.]

### InStatus

A status page tool for communicating maintenance and outage info internally (and eventually to customers). Functions:

1. Communicates scheduled maintenance windows and any unexpected outages or downtime internally
2. Tracks and manages “incidents,” including their resolution status and communication with customers.

### Kafka / Apache Kafka

Tool used to build real-time streaming data pipelines and applications that adapt to the data streams. Producers publish messages to a topic, the broker stores them in the order received, and consumers (DataStax Connector) subscribe and read messages from the topic. In other words, it’s a distributed streaming message queue. Messages (records) are stored as serialized bytes; the consumers are responsible for de-serializing the message.

### Kafka message format

The format chosen for data messages passed around by Kafka. These can have any format - the most common are string, JSON, and Avro.

### Kong

[WIP on the Confluence page — no definition yet.]

### KYC

Know Your Customer.

### LATAM

Latin America. Refers to the Latin American “business zone,” not the geographical zone (although there’s a lot of overlap).

### LaunchDarkly

Framework for feature flag handling - used for adding experimental/dev features to MFD. More information on [LaunchDarkly website](https://launchdarkly.com/).

### Lodging business

Hotel, hostel, motel, bed & breakfast, guest house, vacation rental, outdoor lodge, campground, RV park, or any other type of short-term rental property/room.

### LOS

Length of Stay.

### LPM

Local Payment Methods. These are payment options that cater to specific regions or localities, allowing users to make transactions using methods that are popular or widely accepted in their area. LPMs enhance payment flexibility by accommodating diverse consumer preferences, which can include options like wallets, bank transfers, or other alternative payment solutions. In short: LPMs are a subset of APMs that are specific to a country or region (e.g. iDEAL in the Netherlands, Boleto in Brazil).

### Mean time to recovery (MTTR)

Average time it takes to recover from a product or system (etc) failure. Includes the full time of the outage: from the time the system/product/etc fails, to the time it’s fully operational again. MTTR is a measure of the speed of your full recovery process.

Calculated by adding up all the downtime in a specific period and dividing it by the number of incidents. e.g. if we used a 24-hour period, and our systems were down for 30 minutes in 2 separate incidents in that period, our MTTR would be 15 minutes (30 minutes downtime / 2 incidents = MTTR of 15).

### Metasearch advertising

Listing your lodging business on a metasearch site (e.g. TripAdvisor), including rates and room availabilities/vacancies.

### Metasearch engine

Search engine that aggregates the results from multiple search engines. Example: Skyscanner, which aggregates the results of searches on various travel agencies. More common metasearch engine examples: TripAdvisor, Google Hotels. In the context of lodging businesses, metasearch engines show the current rates of many different properties in any given destination.

### MFD MA PMS API (MMPA)

Core foundation of all myfrontdesk (MFD) interactions with MA (myallocator). Codebase is found here: https://bitbucket.org/cloudbeds/accessa/src/master/application/libraries/myallocator/v4/. A backend-only library - essentially a REST API that handles (among other things):

- Create/update/delete calls for users/properties/rooms
- ARIUpdate logic
- Rateplan integrations
- API interactions between MFD and MA (and thus interactions with channels)
- Updating local MFD cache
- No Show reporting

### Microapp

In a cloudbeds context, it refers to a microfrontend. This is slightly different from the general definition (a small, focused, single use case application).

### Microfrontend

Type of frontend architecture where a webapp’s frontend is divided into different modules or individual functions (implemented autonomously), that act as small self-contained units. Each module can be developed, tested, and deployed independently, enabling frontend teams to work on specific features or functions within the app, and giving frontend teams the same level of flexibility and speed that microservices provide to backend teams.

In other words, the idea is to think about a website or web app as a composition of features which are owned by independent teams. Note that micro-frontends take this approach to an extreme, even allowing entire separate tech stacks to exist between each other. Popularized by Spotify. [More info at this link](https://www.aplyca.com/en/blog/micro-frontends-what-are-they-and-when-to-use-them).

### Multi-factor authentication (MFA)

The requirement to use a second user verification method (besides username and password) when logging into a service.

### Multi-tenant/multitenant

In a multi-tenant software architecture, a single instance of a software application (and its underlying database and hardware) serves multiple tenants (or user accounts).

A tenant is a group of users who share a common access with specific privileges to the software instance. With a multitenant architecture, a software application is designed to provide every tenant a dedicated share of the instance - including its data, configuration, user management, tenant individual functionality and non-functional properties.

### Multicurrency

Involving or using more than one currency (e.g. using both Canadian currency and American currency).

- Note that this is currently poorly supported by Cloudbeds. The Cloudbeds PMS currently only supports multicurrency for cash transactions. It doesn’t support it for currency conversions associated with debit transactions (room rates, taxes, fees, items), or any other type of payment transaction.

### myallocator (MA)

Channel management component of Cloudbeds (i.e. CB’s channel manager), and the primary communicator with third-party OTAs. Uses Perl, Bootstrap, MySQL. [Main repo is at this link](https://bitbucket.org/cloudbeds/myallocator/).

### mybookings

Legacy name for Cloudbeds' booking engine, which is now simply called Booking Engine.

### myfrontdesk (MFD)

Cloudbeds' property management system (PMS). Core hotel-management application, and what CB actively sells to its customers. All other platforms integrate with MFD to support and drive MFD functionalities. Uses PHP with some Python & Java, React with some Vue, CodeIgniter 3, and MySQL.

- Main repos:
  - https://bitbucket.org/cloudbeds/accessa/src/master/
  - https://bitbucket.org/cloudbeds/myfrontdesk-front/
  - https://bitbucket.org/cloudbeds/myfrontdesk-docker-local/
- Access locations:
  - [hotels.cloudbeds-local.com](https://hotels.cloudbeds-local.com/) (If running local backend docker containers, from https://bitbucket.org/cloudbeds/myfrontdesk-docker-local/).
  - Example location: property [https://hotels.cloudbeds.com/connect/170727#/dashboard](https://hotels.cloudbeds.com/connect/170727#/dashboard)

### NextGen components (Nebula)

Name of Cloudbeds' design system (new as of 2024-05). It introduces much nicer looking pages, reduced redundancy, and improved navigation; along with introducing the concepts of “time on task and “number of clicks.”

- This isn’t just a visual transition - Nebula is also built on top of more recent tech.
- The team associated with building it is called “NGU,” for “NextGen UX”

### NGU

NextGen UX - the team responsible for building NextGen components (Nebula). See https://cloudbeds.atlassian.net/wiki/spaces/N for more info.

### No Show Reporting

[WIP on the Confluence page — no definition yet.]

### Node.js

Not a language: essentially just Typescript/Javascript on the backend [*]. Most common server framework: Express.js. (Note: should only be used with Typescript).

[*] There’s more to it than that if you get technical, but this definition should work for our purposes.

### OKRs

Objectives and key results. How you track progress, create alignment, and encourage engagement around measurable goals.

- Objective (O) = what is to be achieved: should be significant, concrete, action-oriented, and (ideally) inspirational. Intention is to block against fuzzy thinking and execution.
- Key Results (KRs) benchmark and monitor how we get to the objective. Should be measurable, verifiable, specific, time-bound, and aggressive yet realistic. They’re considered “binary” - i.e. they were either reached or not, with no gradient.

### ORT

Former vacation rental component of Cloudbeds. Since then CB has become an Airbnb preferred partner, and ORT was sunsetted (on Sep 30, 2023) after CB developed their own multiproperty functions on the Cloudbeds PMS. Used Java, Tomcat, Bootstrap, and MySQL.

### OTA

Online travel agency. Examples: AirBnb, [Booking.com](http://Booking.com), [Trip.com](http://Trip.com).

### OTA channel manager

Tool used to manage online travel agents (OTAs) in a single platform. Often used by lodging business sales and revenue managers to update rooms and rates in real-time. Syncs your hotel prices and availability across your PMS and all connected OTA channels (which may include places like Booking.com, Expedia, and [Airbnb](https://www.siteminder.com/channel-manager/airbnb-hotels/)). Previously called myallocator (the name of the company Cloudbeds purchased for the purpose of acquiring its channel manager).

### OUTSITE

The name of a VIP group of properties, listed in [this spreadsheet](https://docs.google.com/spreadsheets/d/1H1J71VXEk9qF79bht2bwcjrx1WXeEzZCTPRZIYMiZX4/edit?gid=1546730474#gid=1546730474). It represents a large chunk of business for Cloudbeds.

- Notable event: Threatened to cancel in 2024-09 as a result of payment issues

### Overbookings

Booking a lodging business past 100% occupancy. Generally not desirable, but some lodging businesses choose to do it anyway for a variety of reasons. Cloudbeds allows this using the Allow Additional Bookings, and Allow Overbookings features. See [Overbooking features in Cloudbeds PMS doc](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/115003138008-Overbooking-features-in-Cloudbeds-PMS) for more info.

### Oxxo

Popular online payment method used for paying bills and settling online purchases. Caters to customers who prefer cash transactions or lack access to digital payment methods. Primarily used in Latin American markets. More info on [associated Stripe page](https://stripe.com/en-ca/resources/more/oxxo-an-in-depth-guide).

Associated with a chain of Mexican convenience stores.

### P2PE

Point-to-point encryption. This is an encryption standard (established by the Payment Card Industry Security Standards Council) stipulating that cardholder info is encrypted immediately after the card is used with the merchant’s point-of-sale terminal, and not decrypted until it has been processed by the payment processor.

- How it works: by encrypting card data as soon as it’s taken from the payment processor, with an algorithm that turns the data into an unreadable code (a “token”). The token is then transferred to the payment processor, where it’s decrypted with a secure key. Since decryption takes place electronically, the merchant never comes into contact with customer financial data.

### PagerDuty (PD)

Main incident management tool. Monitors health of services, escalates when a service has an issue, and triggers an incident response plan that includes steps to handle the issue and try to prevent it in future.

Cloud-based incident management platform used at Cloudbeds. Aimed at enhancing reliability by monitoring services, allowing us to quickly address issues as they arise. Integrates with various monitoring tools to detect anomalies and trigger alerts, which are then managed through our custom-defined escalation policies. More info available at https://cloudbeds.atlassian.net/wiki/spaces/DST/pages/2819555329.

### Pay by Link (PBL)

One of CBPay’s functionalities. It allows the user to send a payment link to a guest, who receives it by email (note: in the near-future text will also be available using Whistle). View [the demo](https://www.cloudbeds.com/compass/q2-2024/) from Cloudbeds' Compass webinar for more info and an example of how it works.

### Payment allocation (PA)

Allows you to "allocate" a payment or a refund to a specific revenue item. Used to track/record payments for separate items. Example: a guest purchased a soda and towel, and wants to partially pay the outstanding balance. To keep a record of **when** and **which** item was paid, you may **allocate** the partial payment to the soda or the towel. ([Link to official guide](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/360007352454-Payment-Allocation-Overview))

### Payment gateway

Technology that reads payment cards and sends customer information to the merchant acquiring bank for processing. In other words, technology used by merchants to accept card payments from customers. Note that they are interfaces used to collect consumer payment information. These are distinct from a payment processor, which is a service that connects the customer's bank to the merchant account and facilitates the actual movement of money.

Example: Square, which emphasizes flexible mobile payments for retail businesses. Allows customers to easily accept payments at ad-hoc locations such as conventions or farmer’s markets, or through roaming storefronts such as food trucks. The merchant can attach a small piece of hardware to their mobile phone, which allows the customer to swipe their payment card for processing through the mobile phone’s electronic connection. The Square Reader sends the payment information to a merchant’s acquiring bank, which then processes the information for the merchant momentarily

### Payment portal

Location to manage transactions on a daily basis, manage chargebacks and view reports ([Link to official overview page](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/21266984898075-Payment-Portal-Overview)). Part of Cloudbeds Payments.

### Payment processor

A service that connects the customer's bank to the merchant account and facilitates the actual movement of money. (Note that this is distinct from a payment gateway).

### Payment types

Refers to one of the following:

- **Authorize**: transaction step where the payment provider or bank verifies that a customer (card holder) has sufficient funds or credit to cover a purchase. It places a hold on those funds without actually transferring them to the merchant’s account.
- **Capture**: the second step in a two-step transaction, following an **authorize**. This process finalizes the hold placed on the funds during the authorization step. An auth must exist and the capture may be for any range up to the authorized amount.
- **Chargeback**: the reversal of funds initiated by the customers' bank or credit card issuer. It occurs when a customer disputes a charge on their account, typically because they believe the transaction was unauthorized, fraudulent, incorrect, or that they did not receive the product or service as expected.
- **Purchase** (aka **charge** or **sale**): an immediate charge to a card. It is a single-step transaction where the payment is authorized and captured simultaneously. Funds are generally immediately transferred from the customer’s account to the merchant’s account.
- **Refund**: The process of returning money to a customer after a transaction has been processed (i.e., funds have already been transferred to the merchant's account). It is initiated by the merchant. A refund initiates a reversal of the captured funds back to the customer’s payment method, often with an associated record of the refund on both the merchant’s and customers' bank statements.
- **Void**: an action taken to cancel a transaction that has been authorized but not yet captured. When a void is performed, it effectively releases the hold on the funds in the customer’s account, making them available again.

### Payments SDK

Tool to simplify integration of payment processing functionality into Cloudbeds' own React applications (links: [main doc](https://docs.google.com/document/d/1w51MzQVMfKNS6td8G6BsphE4KevWG0ZKGdM7G6Hd5DI/edit#heading=h.ncnagvxy7xhr), and [code repository](https://github.com/cloudbeds/payment-element/tree/main)). Provides a set of intuitive and customizable UI elements. Also known as “Payment Element.” Features:

- Component to render a payment form, with support for all implemented payment methods and providers.
- Renders necessary billing fields based on property configurations.
- Displays only the available payment methods for the specific property.
- Manages 3DS and other external redirection business logic.

### PCI

Payment card industry. Usually used in the context of “PCI Compliance” (see below).

### PCI Compliance

Achieving PCI compliance as a company means carefully following a set of 12 technical and operational standards (developed and managed by the PCI Security Standards Council) aimed at helping secure and protect credit card data that’s: 1. provided by cardholders; and 2. transmitted through card processing transactions. Credit card companies mandate PCI compliance to help ensure the security of credit card transactions in the payments industry. [Full list of requirements](https://www.digitalguardian.com/blog/what-pci-compliance).

### Personal Identifiable Information (PII)

Any representation of information that permits the identity of an individual to whom the information applies to be reasonably inferred by either direct or indirect means. [Side note: it’s NOT P11 (pee-eleven), it’s pee-eye-eye].

### POS

Point-of-sale. The place a financial transaction occurs.

### POS Offline Payment

A processor-less, record-only payment method in the Cloudbeds POS for money collected outside the app. When enabled in a property's MFD payment-method settings, it appears alongside Cash in the Payment SDK. The payment records immediately as successful with no processor call, no cash-drawer interaction, and no refund support (void only). Distinct from POS offline operation, where card payments made while disconnected are queued and replayed on reconnect.

- **How it works:** The Payment SDK displays the method when the property's v2 settings include it. On selection the SDK returns a `cbpm1_…` payment-method hash. The POS app creates the MFD payment from that hash and registers it with pos-service. MFD records it as successful/completed immediately.
- **POS receipt vs MFD folio:** pos-service registers POS Offline Payments under the `cash` tender, so POS orders and receipts may display "Cash" while the MFD folio and activity log show "POS Offline Payment".
- **Code touchpoints:** `payments-processing-php` (`PosOfflinePaymentMethod`, `PaymentMethodType::POS_OFFLINE_PAYMENT`), `mfd` (migration `Version20261020152133_AddPosOfflinePaymentMethod`, `PosOfflinePaymentMethodEnablementFixService`), `payment-sdk-workspaces` (eligibility + RN charge screen), `pos-app` (payment.tsx charge flow).
- **Rollout:** [PAYM-17962](https://cloudbeds.atlassian.net/browse/PAYM-17962) (MFD settings path), [PAYM-18085](https://cloudbeds.atlassian.net/browse/PAYM-18085) (payments-processing-php lib), [PAYM-18166](https://cloudbeds.atlassian.net/browse/PAYM-18166) (POS app integration). All merged as of October 2026.

### Poster POS

A specific point-of-sale system created by the company “Poster.” Provides (among other things) real-time reporting of inventory, finances, and analytics, along with inventory management, floor plan and counter service setup, payment handling, etc. [Can integrate with Cloudbeds](https://joinposter.com/en/tour/addons/cloudbeds). For more info, see [Poster website](https://joinposter.com/en).

### Pricing Intelligence Engine (PIE)

Gathers and displays market data in real-time, serving as a Revenue Management System (RMS). Streamlines complicated pricing decisions. Functionality includes letting a user see their KPIs in real-time & compare them to past KPIs, track how their lodging business rates compare to their competitors, set up automated rules to automatically change prices, etc. See [PIE: Everything You Need To Know](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/360002860393-PIE-Price-Intelligence-Engine-Everything-you-need-to-know) for more info.

### Property management system (PMS)

Software that facilitates a hotel's reservation management and administrative tasks. Most important functions include front-desk operations, reservations, channel management, housekeeping, rate and occupancy management, and payment processing. See MFD for Cloudbeds' PMS offering (our main product)

Software program that property owners and workers use to manage the day to day running (reservation management and administrative tasks) of their business. Most important functions: front-desk operations, reservations, channel management (i.e. online booking availability), housekeeping, rate and occupancy management, payment processing, reporting. Main benefit: it streamlines property operations. Cloudbeds' PMS is called myfrontdesk.

### PSD / PSD2

PSD = Payment Systems Directive. A European regulation for electronic payment services that’s intended to make payments more secure in Europe, boost innovation, and help banking services adapt to new technologies. PSD2 is an amendment to PSD aimed at improving consumer protection, boosting competition and innovation in the sector, and reinforcing security in the payments market. [[Link containing more details](https://www.bbva.com/en/economy-and-finance/everything-need-know-psd2/)]

### PTO

Paid time off.

### PWA (CB PWA)

Progressive web application (webapp) - a mobile-friendly webapp autodownloaded on visiting a website. The CB PWS is Cloudbeds' progressive webapp.

### Quick meeting

Long meeting.

### Rate module (RM)

A module responsible for receiving, storing, and servicing hotel rate data and its dependent information (“rateshop”, “ratemarket”, “schedules”). Serves as an application layer proxy to Rate Metrics for platforms. Can store data throughout the process at a vendor level (such as rateshops and schedules). Allows any platform integrating with the Rate Module to avoid implementing common mechanisms usually required by integrations. Part of PIE. Also known as the compset-rates microservice. [See codebase for more info](https://bitbucket.org/cloudbeds/microservice-compset-rates/src/master/).

- Note that the platforms (and not the rate module itself) are responsible for implementing rules and processes around this rate data.

### Rateplan

[WIP on the Confluence page — no definition yet.]

### Retargeting

Online advertising method of reaching out to previous visitors of your webapp (often by displaying ads or sending emails).

### Revenue management system (RMS)

Analyzes a combo of competitor rates, historical rates, market dynamics, and inventory levels to predict demand & give rate recommendations. A good RMS automates the entire process and generates rates that maximize revenue and profitability. i.e. it's about using real-time data to make informed decisions and ensure the right products and services are sold to the right consumer at the right price and time. When applied to lodging businesses, revenue management focuses on maximizing room revenues by predicting room demand and adjusting prices accordingly.

### Rock hard data

You are mishearing. What’s being said is “raw card data.” In other words, unencrypted, directly accessible credit card data.

### Shared inventory

The practice of selling the same physical room under multiple layouts ([link to relevant Cloudbeds page](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/6318234131483-Shared-Inventory-Everything-you-need-to-know)). Example: the same physical room at the property could be sold as both a dorm room or a private room. Note that this idea is deprecated and has been superseded by Split Inventory concept.

### SKU (Stock Keeping Unit)

A number or string of alphanumeric characters that uniquely identify a product. Also often called part numbers, product numbers, and product identifiers. Contrast with an item code - an item code is focused on uniquely identifying the product with a mostly arbitrary ID, while an SKU is broken up into sections that identify characteristics of the product.

### Smart policies

Reservation contracts that enable hoteliers to charge a specific amount or percentage at specific times - e.g. booking, _n_ days before a cancellation period, and/or on both cancellations and no-shows. See https://cloudbeds.atlassian.net/wiki/spaces/AD/pages/3121053697 for more info.

### Split inventory

Selling a physical space in multiple ways in order to maximize revenue and occupancy ([link to relevant Cloudbeds page](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/8490142666651-Split-Inventory-Everything-You-Need-to-Know)). Encompasses the concept/feature set formerly under “shared inventory.”

### Squads

One of the 3 organizational structures (tribes, squads, guilds) in the Cloudbeds engineering department. Squads are subcomponents of tribes, with each squad focusing on a well-defined product area. Example: “Amplify,” the team that works on add-on digital marketing integration in the Cloudbeds platform, which handles metasearch reservations

### SRE

Site reliability engineering. The practice of using software tools to automate IT infrastructure tasks such as system management and application monitoring. An SRE team focuses on the stability of the production environment and delivery of new features and fixes to it. Their job is essentially to maximize uptime, avoid service interruptions on deployment, prevent slowdowns, etc.

### SSO

Single sign-on. Authentication method that enables users to securely authenticate with multiple applications and websites by using just one set of credentials. In other words, a mechanism for using a sign-in process on one webapp to sign onto other webapps too.

### Stripe Direct

A hotel using “Stripe Direct” has their own Stripe account, which they’re using in Cloudbeds. In contrast, if they’re using Stripe Platform/CBPay Stripe, the Stripe account is created by Cloudbeds on their behalf.

### Strong Customer Authentication (SCA)

Regulatory requirement under the Revised Payment Services Directive (PSD2) in the EU, mandating that online card payments must undergo MFA to enhance security.

### Subresource Integrity (SRI)

A security feature that lets browsers verify that files they fetch are delivered without unexpected manipulation. Works by allowing you to provide a cryptographic hash that a fetched file must match. Mozilla page with more info: https://developer.mozilla.org/en-US/docs/Web/Security/Subresource_Integrity.

### Terraform

An infrastructure as code tool aimed at safely & predictably provisioning and managing infrastructure in any cloud (See [Terraform website](https://www.terraform.io/) for more info). Use cases include (but aren’t limited to):

1. Kubernetes management;
2. Automating infrastructure provision by expressing it as deployable code;
3. Provisioning services from multiple cloud service providers (e.g. both AWS & Azure);
4. Managing virtual images;
5. integrating infrastructure deployments with existing CI/CD workflows.

Note that [Cloudbeds supports automated deployments with Terraform for both Bitbucket and Github](https://cloudbeds.atlassian.net/wiki/spaces/INFRA/pages/2574712900).

### Token vault

The location tokens are stored and associated with the original payment data (e.g. CC details), on a remote server handled by a tokenization service (such as TokenEx). This data is later used for detokenization, which grabs the credit card (CC) info associated with the token.

### TokenEx

A tokenization and payments enrichment platform built to protect highly sensitive data (particularly credit card info), while remaining highly flexible in how customers can access, store, and secure data. Cloudbeds currently uses TokenEx to securely store credit card (CC) details, and for 3rd party integrations (such as with PayPal).

### Tokenization (payments)

Security method that replaces sensitive payment info (e.g. CC numbers) with a token (a unique, random set of characters). This keeps payment data safe during transactions, because the actual credit card (CC) info isn’t used or stored. If someone were to access the token, they couldn't use it to make fraudulent purchases, since it doesn't contain the real CC details. This makes payments more secure and lowers the risk of data breaches and fraud. [How it works](https://stripe.com/en-ca/resources/more/payment-tokenization-101#how-does-tokenisation-work).

### Transactions report

Financial report for your property, where transactions refer to either revenue for the property such as food and beverage charges, and Room and Tax charges (Debits); or to payments made by the guest, such as credit card or cash payments (Credits). A variety of financial reports can be generated for a lodging company from the transaction report section. Examples (and method of setting up each):

- Income Report (Uncheck "Select all Debits" section to access, leaving only Credits selected).
- Room & Tax Report (Uncheck "Select all Debits" and "Select all Credits". Once that's done and everything is unchecked, go to Debits and select "Room Rate" as well as "Taxes and Fees")
- Items & Services Reports (Uncheck "Select all Credits" and uncheck all debits that are not associated with Items & Services).

In all cases it will generate a document containing the following fields: User, Date/Time, Room, Name/Surname, Reservation Number, Transaction Code (_TRN Code_) [appears when a charge or payment was added to a folio manually], description, check-in / Check-out, reservation status, notes, quantity (of items), and debit / credit. (See https://myfrontdesk.cloudbeds.com/hc/en-us/articles/217995928-Transactions-Report for more info).

### Transactions table

Central hub for keeping financial accounts, where all the operations with financial and economic impact are entered (i.e. a record of all payments and expenses).

- Used by the Folio, Payments, and Reservation & Guest teams (3 of the 4 squads in the Property Management tribe; created by Accounting squad of Property Management).

### Tribes

The largest of the 3 major organizational structures (tribes, squads, guilds) in the engineering department. Each tribe mirrors a customer-facing function, so we can ensure that most product features and squads fit neatly into one of them. Example: Central Reservations, which builds and maintains functions that pull reservations from a variety of sources, such as OTAs, third-party booking engines, CB’s own booking engine (previously called “mybookings”), etc.

### VAT

Value-added tax. Similar to a sales tax in some respects, except that with a sales tax, the full amount owed to the government is paid by the consumer at the point of sale. With a VAT, portions of the tax amount are paid by different parties to a transaction. Essentially a sales tax paid again each time a transaction occurs in a chain of transactions, instead of when directly facing the customer.

### Virtual Credit Card (VCC)

Digital version of a credit card, which uses a disposable number that’s different from what’s on the physical card. This feature adds an extra layer of protection in online and card-not-present transactions, by preventing the physical card’s information from being exposed by a data breach (since the information generated by the card issuer usually expires after one transaction).

### VRBO

Name of a vacation rental oriented OTA (similar to airbnb), that integrates into CB PMS via myallocator. One of Cloudbeds' partners. VRBO originally stood for “Vacation Rentals by Owner.”

### Vuex

State management (on the frontend) pattern and library for Vue.js. Acts as a centralized store for all components in an application, with rules ensuring state can only be mutated in a predictable fashion. [Link](https://vuex.vuejs.org/)

### Walk-in guest

Guest who arrives as a lodging business (e.g. hotel, hostel) without a reservation.

### Walked

When a lodging business (generally a hotel) tells a traveler with a confirmed reservation that it does not, in fact, have an available room and instead books a room for the guest at another lodging business, the guest has been “walked.”

### Whistle

CB’s bidirectional guest-host messaging integration. In other words, a [tool](https://trywhistle.com/how-it-works/) to send (and set up sending) text messages between a lodging business’s host and a guest staying there. [See repo for more info](https://github.com/cloudbeds/gx-whistle-dashboard). See also the [Whistle for Cloudbeds official documentation page.](https://myfrontdesk.cloudbeds.com/hc/en-us/categories/7838856667035-Whistle-for-Cloudbeds)

- Example use of Whistle: let guests message a lodging business if they to book an additional service or make a request.

### Whitelabel (PMSs context)

Tool that allows properties to customize their Booking Engine page with their own branding and colors, maintaining their brand identity consistently across the web. Cloudbeds Amplify offers a color picker tool in Cloudbeds PMS that allows properties to select and apply custom colors to their Booking Engine.

### Zephyr

Comprehensive in-Jira test management tool/framework/harness. Lets you plan, manage, and measure your testing inside Jira, and handles the entire testing and integration process. Particularly essential: Zephyr Scale. [Cloudbeds integration npm package](https://bitbucket.org/cloudbeds/zephyr-scale-integration). Link to main support website: https://support.smartbear.com/zephyr-scale/. See https://cloudbeds.atlassian.net/wiki/spaces/QE/pages/2307194935 for more information.

## Acronyms

| Acronym | Meaning |
|---|---|
| 3DS | [3D Secure](#3d-secure-3ds) |
| APAC | [Asia-Pacific](#apac) |
| APM | [Alternative Payment Methods](#apm-alternative-payment-methods) |
| AR | [Accounts Receivable](#accounts-receivable-ar) |
| ARI | [Availability, Rates, and Inventory](#ari) |
| ARR | [Annual Recurring Revenue](#arr) |
| BE | [Backend (web server)](#be) |
| BENG | [Booking Engine (Jira name)](#beng) |
| BET | [Back-End Template](#bet-back-end-template) (legacy MFD frontend module pattern) |
| BNPL | [Buy now, pay later](#bnpl) |
| BP | [Billing portal](#billing-portal-bp) |
| CB | [Cloudbeds](#cb) |
| CBPay | [Cloudbeds Payments](#cloudbeds-payments-cbpay) |
| CC | [Credit card](#cc) |
| CFAR | [Cancel for any reason](#cancel-for-any-reason-cfar) |
| CI | [CodeIgniter](#ci-php) |
| CI/CD | [Continuous integration and continuous delivery/deployment](#cicd-or-cicd) |
| CICD | Synonymous with [CI/CD](#cicd-or-cicd) |
| CNP | [Card-not-present](#card-not-present-cnp-transaction) |
| CRM | [Customer Relationship Management](#crm-cloudbeds) |
| ENS | [Event Notification Service](#event-notification-service-ens) |
| FE | [Frontend (web page/app)](#fe) |
| FF | [Feature Flag](#feature-flag-ff) |
| FOL | [Folio](#folio-fol-at-cloudbeds) |
| GDS | [Global distribution system](#global-distribution-system-gds) |
| GX | [Guest experience](#guest-experience-gx) |
| HTS | Hopper Technology Solutions — the CFAR provider (see [Cancel for any reason (CFAR)](#cancel-for-any-reason-cfar)) |
| KPI | Key performance indicator |
| KYC | [Know Your Customer](#kyc) |
| LATAM | [Latin America](#latam) |
| LOS | [Length-of-stay](#los) |
| LPM | [Local Payment Methods](#lpm) |
| MA | [MyAllocator](#myallocator-ma) |
| MB | MyBookings |
| MFA | [Multi-factor authentication](#multi-factor-authentication-mfa) |
| MFD | [MyFrontDesk](#myfrontdesk-mfd) |
| MMPA | [MFD MA PMS API](#mfd-ma-pms-api-mmpa) |
| MR | Merge request (to a git repo) |
| MTTR | [Mean time to recovery](#mean-time-to-recovery-mttr) |
| NGU | [NextGen UX](#ngu). Also see [NextGen Components (Nebula)](#nextgen-components-nebula) |
| OTA | [Online travel agency](#ota) |
| P2PE | [Point-to-point encryption](#p2pe) |
| PA | [Payment allocation](#payment-allocation-pa) |
| PBL | [Pay by Link](#pay-by-link-pbl) |
| PCI | [Payment card industry](#pci) |
| PCS | Payments configuration service |
| PD | [PagerDuty](#pagerduty-pd) |
| PIE | [Pricing intelligence engine](#pricing-intelligence-engine-pie) |
| PII | [Personal Identifiable Information](#personal-identifiable-information-pii) |
| PMS | [Property management system](#property-management-system-pms) |
| POS | [Point of sale](#pos) |
| PSD | [Payment Systems Directive](#psd--psd2) |
| PTO | [Paid Time Off](#pto) |
| PWA | [Progressive web application](#pwa-cb-pwa) |
| RM | [Rate module](#rate-module-rm) |
| RMS | [Revenue management system](#revenue-management-system-rms) |
| SCA | [Strong Customer Authentication](#strong-customer-authentication-sca) |
| SKU | [Stock Keeping Unit](#sku-stock-keeping-unit) |
| SRE | [Site Reliability Engineering](#sre) |
| SRI | [Subresource Integrity](#subresource-integrity-sri) |
| SSO | [Single sign on](#sso) |
| TF/tf- | [Terraform](#terraform) |
| TRN code | Transaction code |
| VAT | [Value added tax](#vat) |
| VCC | [Virtual credit card](#virtual-credit-card-vcc) |
| WIP | Work-in-progress |

## Related glossaries

- [Amplify Glossary](https://cloudbeds.atlassian.net/wiki/spaces/AMP/pages/2490499083)
- [Billing Portal Glossary](https://cloudbeds.atlassian.net/wiki/spaces/BPS/pages/2591424564)
- [Cloudbeds Payments Glossary](https://myfrontdesk.cloudbeds.com/hc/en-us/articles/360056912294-Cloudbeds-Payments-Glossary)
- [AT space glossary](https://cloudbeds.atlassian.net/wiki/spaces/AT/pages/3794534427)
- [QA space glossary (second)](https://cloudbeds.atlassian.net/wiki/spaces/QA/pages/960462906) — a second glossary also lives [here](https://cloudbeds.atlassian.net/wiki/spaces/~5a09e5d2ddbd515de42b92bf/pages/2868314122)
- [QA glossary](https://cloudbeds.atlassian.net/wiki/spaces/QA/pages/642941609)
- [SRE glossary](https://cloudbeds.atlassian.net/wiki/spaces/SRE/pages/2871296019) (with glossary)
