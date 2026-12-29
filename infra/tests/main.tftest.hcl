# Checks the setup against a pretend Azure, so it needs no account and costs nothing.

mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.ManagedIdentity/userAssignedIdentities/recap-app"
      principal_id = "11111111-1111-1111-1111-111111111111"
      client_id    = "22222222-2222-2222-2222-222222222222"
    }
  }
  mock_resource "azurerm_storage_account" {
    defaults = {
      id                    = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.Storage/storageAccounts/recaptest"
      primary_blob_endpoint = "https://recaptest.blob.core.windows.net/"
    }
  }
  mock_resource "azurerm_cosmosdb_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.DocumentDB/databaseAccounts/recap-test"
    }
  }
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.OperationalInsights/workspaces/recap-test"
    }
  }
  mock_resource "azurerm_service_plan" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.Web/serverFarms/recap-test"
    }
  }
  mock_resource "azurerm_function_app_flex_consumption" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/recap/providers/Microsoft.Web/sites/recap-test"
    }
  }
}

variables {
  location         = "francecentral"
  code_hash        = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
  reader_published = true
}

run "stays_inside_the_free_amounts" {
  command = plan

  assert {
    condition     = azurerm_cosmosdb_account.notes.free_tier_enabled && azurerm_cosmosdb_account.notes.capacity[0].total_throughput_limit == 1000
    error_message = "The database must use the free tier and refuse anything above it."
  }
  assert {
    condition     = azurerm_cosmosdb_sql_container.items.throughput <= 1000
    error_message = "The free tier covers 1000 request units a second."
  }
  assert {
    condition     = length(azurerm_cosmosdb_account.notes.geo_location) == 1
    error_message = "Every extra region doubles the database bill."
  }
  assert {
    condition     = azurerm_service_plan.app.sku_name == "FC1" && azurerm_function_app_flex_consumption.app.maximum_instance_count <= 2
    error_message = "The app must be billed per use, with at most two copies."
  }
  assert {
    condition     = length(azurerm_function_app_flex_consumption.app.always_ready) == 0
    error_message = "Copies that are always ready are billed day and night."
  }
  assert {
    condition     = azurerm_log_analytics_workspace.logs.daily_quota_gb <= 0.15
    error_message = "Logs must stay below the free 5 GB a month."
  }
}

run "has_no_keys_and_no_public_files" {
  assert {
    condition     = !azurerm_storage_account.files.shared_access_key_enabled && !azurerm_storage_account.files.allow_nested_items_to_be_public
    error_message = "Storage must have no keys and no public files."
  }
  assert {
    condition     = !azurerm_cosmosdb_account.notes.local_authentication_enabled
    error_message = "The database must have no keys."
  }
  assert {
    condition     = azurerm_function_app_flex_consumption.app.https_only && azurerm_function_app_flex_consumption.app.storage_authentication_type == "UserAssignedIdentity"
    error_message = "The app must use HTTPS and its own identity."
  }
}

run "only_new_pdfs_start_the_reader" {
  command = plan

  assert {
    condition = (
      azurerm_eventgrid_system_topic_event_subscription.new_lecture[0].subject_filter[0].subject_begins_with == "/blobServices/default/containers/lectures/"
      && azurerm_eventgrid_system_topic_event_subscription.new_lecture[0].subject_filter[0].subject_ends_with == ".pdf"
    )
    error_message = "Other files, such as the app's own code, must not start the reader."
  }
}

run "first_time_waits_for_the_function" {
  command = plan
  variables {
    reader_published = false
  }

  assert {
    condition     = length(azurerm_eventgrid_system_topic_event_subscription.new_lecture) == 0
    error_message = "Events can't be connected before the function exists."
  }
}

run "refuses_a_code_that_is_not_a_hash" {
  command = plan
  variables {
    code_hash = "my-secret-code"
  }
  expect_failures = [var.code_hash]
}
