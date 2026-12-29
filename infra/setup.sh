#!/usr/bin/env bash
# One-time setup, run by a person in Azure Cloud Shell (https://shell.azure.com, choose Bash).
# It gives GitHub permission to publish Recap, without storing a password, and makes your access code.
# Safe to run again.
#
#   LOCATION=swedencentral bash infra/setup.sh    # to choose the region yourself
#   NEW_CODE=yes bash infra/setup.sh              # to replace a lost or leaked access code
set -euo pipefail

APP_GROUP=recap
SETUP_GROUP=recap-setup
IDENTITY=recap-github

cd "$(dirname "$0")"
say() { printf '\n==> %s\n' "$*"; }
stop() { printf '\n%s\n' "$*" >&2; exit 1; }

gh auth status >/dev/null 2>&1 || gh auth login --hostname github.com --git-protocol https --web
repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
# GitHub signs its requests with the names and permanent ids of the owner and repository.
subject=$(gh api "repos/$repo" --jq '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id):ref:refs/heads/main"')

subscription=$(az account show --query id -o tsv)
tenant=$(az account show --query tenantId -o tsv)
say "Subscription: $(az account show --query name -o tsv)"

cat <<'COST'

What this costs
  Database, events and logs   free, kept inside Azure's free monthly amounts
  Running the app             free up to roughly 5,000 visits a month
  File storage                NOT free, but tiny: expect a few cents a year from your credit
COST
if [[ ${YES:-} != yes ]]; then
  read -r -p "Type yes to go on: " answer
  [[ $answer == yes ]] || stop "Stopped. Nothing was created."
fi

say "Switching on the Azure services (can take a few minutes)"
for service in Microsoft.Web Microsoft.DocumentDB Microsoft.EventGrid Microsoft.Storage Microsoft.ManagedIdentity \
  Microsoft.OperationalInsights Microsoft.Insights Microsoft.AlertsManagement; do
  az provider register --namespace "$service" --wait
done

# Azure gives one free database per subscription. A second one would cost money, so check first.
taken=$(az cosmosdb list --query "[?enableFreeTier && resourceGroup!='$APP_GROUP'].name" -o tsv)
[[ -z $taken ]] || stop "Your free Cosmos DB is already used by: $taken. Recap would cost money, so nothing was created."

# Student subscriptions only allow a few regions, so find one that is allowed and has everything,
# closest to Luxembourg first.
known=$(gh variable get AZURE_LOCATION --repo "$repo" 2>/dev/null || true)
LOCATION=${LOCATION:-$known}
if [[ -z $LOCATION ]]; then
  plain() { tr -d ' ' | tr '[:upper:]' '[:lower:]'; }
  allowed=$(az policy assignment list --query '[].parameters.listOfAllowedLocations.value[]' -o tsv | plain)
  offered=$(az functionapp list-flexconsumption-locations --query '[].name' -o tsv | plain)
  for region in francecentral westeurope germanywestcentral belgiumcentral switzerlandnorth northeurope uksouth \
    italynorth swedencentral norwayeast polandcentral spaincentral austriaeast $allowed; do
    if grep -qx "$region" <<<"$offered" && { [[ -z $allowed ]] || grep -qx "$region" <<<"$allowed"; }; then
      LOCATION=$region
      break
    fi
  done
fi
[[ -n $LOCATION ]] || stop "No suitable region found. Your subscription allows: ${allowed:-unknown}"
say "Region: $LOCATION"

say "Creating two resource groups: one for the app, one for this setup"
for group in "$APP_GROUP" "$SETUP_GROUP"; do
  [[ $(az group exists --name "$group") == true ]] || az group create --name "$group" --location "$LOCATION" -o none
done
app_id=$(az group show --name "$APP_GROUP" --query id -o tsv)

say "Creating the storage account for Terraform's records"
storage=recaptf$(printf %s "$subscription" | sha256sum | cut -c1-15) # the name must be unique in the world
az storage account show --name "$storage" --resource-group "$SETUP_GROUP" -o none 2>/dev/null ||
  az storage account create --name "$storage" --resource-group "$SETUP_GROUP" --location "$LOCATION" \
    --sku Standard_LRS --min-tls-version TLS1_2 --allow-blob-public-access false \
    --allow-shared-key-access false -o none
az storage container-rm create --name tfstate --storage-account "$storage" --resource-group "$SETUP_GROUP" -o none

say "Creating the identity GitHub will use, trusted only for the main branch of $repo"
az identity show --name "$IDENTITY" --resource-group "$SETUP_GROUP" -o none 2>/dev/null ||
  az identity create --name "$IDENTITY" --resource-group "$SETUP_GROUP" --location "$LOCATION" -o none
az identity federated-credential create --name github-main --identity-name "$IDENTITY" --resource-group "$SETUP_GROUP" \
  --issuer https://token.actions.githubusercontent.com --subject "$subject" --audiences api://AzureADTokenExchange -o none
client=$(az identity show --name "$IDENTITY" --resource-group "$SETUP_GROUP" --query clientId -o tsv)
principal=$(az identity show --name "$IDENTITY" --resource-group "$SETUP_GROUP" --query principalId -o tsv)

allow() { # role, scope, and optionally a condition
  az role assignment create --assignee-object-id "$principal" --assignee-principal-type ServicePrincipal \
    --role "$1" --scope "$2" ${3:+--condition "$3" --condition-version 2.0} -o none
}
allow Contributor "$app_id"
allow "Storage Blob Data Contributor" "$(az storage account show --name "$storage" --resource-group "$SETUP_GROUP" --query id -o tsv)"
# The app needs access to its own files, so GitHub must be able to hand out that one role, and no other.
blob_owner=b7e6dc6d-f1e8-4753-8033-0f276bb0955b
allow "Role Based Access Control Administrator" "$app_id" \
  "((!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'})) OR (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$blob_owner})) AND ((!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'})) OR (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$blob_owner}))"

code=
if [[ ${NEW_CODE:-} == yes ]] || ! gh variable get CODE_HASH --repo "$repo" >/dev/null 2>&1; then
  # 20 letters and digits without look-alikes: about 10^30 possibilities, so guessing is hopeless.
  code=$(python3 -c 'import secrets; print("-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5)) for _ in range(4)))')
  # Only this fingerprint of the code leaves this window.
  hash=$(printf %s "${code//-/}" | sha256sum | cut -d' ' -f1)
  gh variable set CODE_HASH --repo "$repo" --body "$hash"
fi

say "Telling GitHub where to publish (these are addresses, not passwords)"
gh variable set AZURE_LOCATION --repo "$repo" --body "$LOCATION"
gh variable set AZURE_TENANT_ID --repo "$repo" --body "$tenant"
gh variable set AZURE_SUBSCRIPTION_ID --repo "$repo" --body "$subscription"
gh variable set TF_STATE_ACCOUNT --repo "$repo" --body "$storage"
gh variable set AZURE_CLIENT_ID --repo "$repo" --body "$client"

say "Waiting two minutes for Azure to apply the permissions, then publishing"
sleep "${WAIT:-120}"
gh workflow run deploy.yml --repo "$repo" --ref main

if [[ -n $code ]]; then
  cat <<CODE

  ************************************************
  *  Your access code:  $code   *
  ************************************************
  Save it in your password manager now. It is not stored anywhere, so it can't be shown again.
CODE
fi
say "Done. The first time takes about 15 minutes. Watch it here: https://github.com/$repo/actions"
