# Everything Recap uses on Azure. GitHub runs this on every change to the main branch.
# Read docs/guide.md for what each part does and what it costs.

terraform {
  required_version = "~> 1.17"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }

  # Terraform's record of what it created. setup.sh makes the storage account,
  # and the workflow passes its name.
  backend "azurerm" {
    container_name   = "tfstate"
    key              = "recap.tfstate"
    use_oidc         = true
    use_azuread_auth = true
  }
}

provider "azurerm" {
  features {
    storage {
      data_plane_available = false # manage the account from outside, without permission to read the files in it
    }
  }
  storage_use_azuread = true # the storage account has its keys switched off
  # setup.sh switches on the Azure services, because the GitHub identity
  # is only allowed to touch one resource group.
  resource_provider_registrations = "none"
}

variable "resource_group" {
  description = "The group setup.sh made for the app."
  type        = string
  default     = "recap"
}

variable "location" {
  description = "The Azure region everything runs in."
  type        = string
}

variable "code_hash" {
  description = "SHA-256 of the access code. The code itself is only known to the owner."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.code_hash))
    error_message = "This must be the 64 character hash that setup.sh makes."
  }
}

variable "reader_published" {
  description = "Whether the read_lecture function is on Azure yet. Events can only be connected to a function that exists."
  type        = bool
}

data "azurerm_resource_group" "app" {
  name = var.resource_group
}

locals {
  # These names must be unique in the world, so they end in a piece of the group's own id.
  name = "recap-${substr(sha256(data.azurerm_resource_group.app.id), 0, 10)}"
}

# Who the app is on Azure. It uses this instead of passwords and keys.
resource "azurerm_user_assigned_identity" "app" {
  name                = "recap-app"
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
}

# File storage: the PDFs, and the app's own code.

resource "azurerm_storage_account" "files" {
  name                            = replace(local.name, "-", "")
  resource_group_name             = data.azurerm_resource_group.app.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS" # three copies in one data centre, the cheapest kind
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false # nobody can use a leaked key if there is none

  lifecycle {
    prevent_destroy = true # a mistake in this file must never delete the lectures
  }
}

resource "azurerm_storage_container" "lectures" {
  name               = "lectures"
  storage_account_id = azurerm_storage_account.files.id
}

resource "azurerm_storage_container" "code" {
  name               = "code"
  storage_account_id = azurerm_storage_account.files.id
}

resource "azurerm_role_assignment" "app_files" {
  scope                = azurerm_storage_account.files.id
  role_definition_name = "Storage Blob Data Owner" # the Functions service itself needs this one
  principal_id         = azurerm_user_assigned_identity.app.principal_id
  principal_type       = "ServicePrincipal"
}

# Database: notes, searchable pages and practice cards.

resource "azurerm_cosmosdb_account" "notes" {
  name                         = local.name
  resource_group_name          = data.azurerm_resource_group.app.name
  location                     = var.location
  offer_type                   = "Standard"
  free_tier_enabled            = true  # 1000 request units a second and 25 GB, free for good
  local_authentication_enabled = false # no keys, only identities

  capacity {
    total_throughput_limit = 1000 # Azure refuses anything above the free amount
  }

  consistency_policy {
    consistency_level = "Session" # you always see your own changes
  }

  geo_location {
    location          = var.location
    failover_priority = 0
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_cosmosdb_sql_database" "recap" {
  name                = "recap"
  resource_group_name = data.azurerm_resource_group.app.name
  account_name        = azurerm_cosmosdb_account.notes.name
}

resource "azurerm_cosmosdb_sql_container" "items" {
  name                = "items"
  resource_group_name = data.azurerm_resource_group.app.name
  account_name        = azurerm_cosmosdb_account.notes.name
  database_name       = azurerm_cosmosdb_sql_database.recap.name
  partition_key_paths = ["/space"]
  throughput          = 1000

  # Only what is searched gets an index. Indexing the page texts too would make every upload slower.
  indexing_policy {
    indexing_mode = "consistent"

    included_path { path = "/kind/?" }
    included_path { path = "/lecture/?" }
    included_path { path = "/due/?" }
    included_path { path = "/words/[]/?" }
    excluded_path { path = "/*" }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_cosmosdb_sql_role_assignment" "app_notes" {
  resource_group_name = data.azurerm_resource_group.app.name
  account_name        = azurerm_cosmosdb_account.notes.name
  role_definition_id  = "${azurerm_cosmosdb_account.notes.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002" # built-in: read and write data
  principal_id        = azurerm_user_assigned_identity.app.principal_id
  scope               = azurerm_cosmosdb_account.notes.id
}

# Logs. The first 5 GB a month are free, and the daily limit keeps it below that.

resource "azurerm_log_analytics_workspace" "logs" {
  name                = local.name
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1
}

resource "azurerm_application_insights" "logs" {
  name                = local.name
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
  workspace_id        = azurerm_log_analytics_workspace.logs.id
  application_type    = "web"
}

# The app: two functions that only run when something happens.

resource "azurerm_service_plan" "app" {
  name                = local.name
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1" # Flex Consumption: billed per second of work, with a free amount every month
}

resource "azurerm_function_app_flex_consumption" "app" {
  name                = local.name
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
  service_plan_id     = azurerm_service_plan.app.id
  https_only          = true

  runtime_name           = "python"
  runtime_version        = "3.13"
  instance_memory_in_mb  = 2048
  maximum_instance_count = 2 # one for visitors and one for reading PDFs, so a rush can't run up a bill

  storage_container_type            = "blobContainer"
  storage_container_endpoint        = "${azurerm_storage_account.files.primary_blob_endpoint}${azurerm_storage_container.code.name}"
  storage_authentication_type       = "UserAssignedIdentity"
  storage_user_assigned_identity_id = azurerm_user_assigned_identity.app.id

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.logs.connection_string
    minimum_tls_version                    = "1.2"
  }

  app_settings = {
    AZURE_CLIENT_ID = azurerm_user_assigned_identity.app.client_id
    STORAGE_URL     = azurerm_storage_account.files.primary_blob_endpoint
    COSMOS_URL      = azurerm_cosmosdb_account.notes.endpoint
    CODE_HASH       = var.code_hash

    # Functions keeps its own notes in the same storage account, also without a key.
    AzureWebJobsStorage__accountName = azurerm_storage_account.files.name
    AzureWebJobsStorage__credential  = "managedidentity"
    AzureWebJobsStorage__clientId    = azurerm_user_assigned_identity.app.client_id
  }

  depends_on = [azurerm_role_assignment.app_files]
}

# The wire between storage and the app: a new PDF calls the read_lecture function.

resource "azurerm_eventgrid_system_topic" "files" {
  name                = local.name
  resource_group_name = data.azurerm_resource_group.app.name
  location            = var.location
  source_resource_id  = azurerm_storage_account.files.id
  topic_type          = "Microsoft.Storage.StorageAccounts"
}

resource "azurerm_eventgrid_system_topic_event_subscription" "new_lecture" {
  count = var.reader_published ? 1 : 0

  name                 = "new-lecture"
  resource_group_name  = data.azurerm_resource_group.app.name
  system_topic         = azurerm_eventgrid_system_topic.files.name
  included_event_types = ["Microsoft.Storage.BlobCreated"]

  subject_filter {
    subject_begins_with = "/blobServices/default/containers/${azurerm_storage_container.lectures.name}/"
    subject_ends_with   = ".pdf"
  }

  azure_function_endpoint {
    function_id                       = "${azurerm_function_app_flex_consumption.app.id}/functions/read_lecture"
    max_events_per_batch              = 1
    preferred_batch_size_in_kilobytes = 64
  }

  retry_policy {
    max_delivery_attempts = 10
    event_time_to_live    = 1440 # minutes
  }
}

output "app" {
  value = azurerm_function_app_flex_consumption.app.name
}

output "url" {
  value = "https://${azurerm_function_app_flex_consumption.app.default_hostname}"
}
