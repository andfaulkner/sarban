ORG="git@github.com:cloudbeds"
repos=(
  # Backend monolith + OpenAPI source
  mfd
  payments-processing-php
  # MFE host & manifest
  mfd-root
  mfd-remotes
  mfd-translations
  mfd-docker-frontend
  # All microfrontend apps
  mfd-accounting
  mfd-amplify
  mfd-av-matrix
  mfd-calendar
  mfd-common
  mfd-common-externals
  mfd-common-libs
  mfd-common-permissions
  mfd-core
  mfd-distribution
  mfd-easy-onboarding
  mfd-folio
  mfd-government
  mfd-group-housing
  mfd-guest-experience
  mfd-heads-and-beds
  mfd-housekeeping
  mfd-insights
  mfd-integrations
  mfd-manage
  mfd-modules
  mfd-payments
  mfd-rate-plans
  mfd-booking-engine
  mfd-visualizations
  mfd-agent
  # Shared NPM packages
  myallocator-sdk-js
  reporting-service-sdk
  mfd-common-mocks
  payment-sdk-workspaces
  # Backend gRPC services
  payments-processing-service
  payments-configuration-service
  payment-methods-service-php
  payment-element-api-service
  accounting-service
  reporting-service
)
failed=()
for repo in "${repos[@]}"; do
  if [ -d "$repo" ]; then
    echo "✅ $repo already exists, skipping"
  else
    echo "📦 Cloning $repo..."
    if ! git clone "$ORG/$repo.git" 2>&1; then
      echo "⚠️  Failed: $repo"
      failed+=("$repo")
    fi
  fi
done
echo ""
echo "🎉 Done. Attempted ${#repos[@]} repos."
if [ ${#failed[@]} -gt 0 ]; then
  echo "❌ Failed repos:"
  printf '   %s\n' "${failed[@]}"
fi
