// Azure deployment sketch for Chapter 95 (software delivery RAG).
//
// STATUS: NOT VALIDATED. This file was written without running `az bicep build` or
// `az deployment group what-if` (the Azure CLI is not installed in the build environment).
// Treat it as a starting point to review, not a tested template.
//
// Resources: Container Apps environment with control-plane and data-plane apps, PostgreSQL
// Flexible Server with the vector extension allow-listed, Azure OpenAI account with an embedding
// deployment (text-embedding-3-large, 1536 dimensions) and a chat deployment, and feature flags
// passed as FF_* environment variables (read by backend/app/feature_flags.py).

targetScope = 'resourceGroup'

@description('Short name prefix for resources.')
param prefix string = 'ch95swd'

param location string = resourceGroup().location

@secure()
param postgresAdminPassword string

@secure()
param serviceSecret string

@secure()
param decisionSigningKey string

@secure()
param identitySecret string

@description('Container image for the backend (built from backend/Dockerfile).')
param backendImage string = 'chapter95-backend:latest'

@description('Azure OpenAI chat deployment name.')
param chatDeploymentName string = 'gpt-4o-mini'

@description('Azure OpenAI embedding deployment name.')
param embeddingDeploymentName string = 'text-embedding-3-large'

param enableAzureEmbeddings bool = false
param enableAzureChat bool = false

var uniq = uniqueString(resourceGroup().id)

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs-${uniq}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env-${uniq}'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: '${prefix}-pg-${uniq}'
  location: location
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '17'
    administratorLogin: 'swdadmin'
    administratorLoginPassword: postgresAdminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
  }
}

resource pgExtensions 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2023-12-01-preview' = {
  parent: pg
  name: 'azure.extensions'
  properties: {
    value: 'VECTOR'
    source: 'user-override'
  }
}

resource aoai 'Microsoft.CognitiveServices/accounts@2024-04-01-preview' = {
  name: '${prefix}-aoai-${uniq}'
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: '${prefix}-aoai-${uniq}'
    publicNetworkAccess: 'Enabled'
  }
}

resource embedDeploy 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: aoai
  name: embeddingDeploymentName
  sku: { name: 'Standard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-large', version: '1' }
  }
}

resource chatDeploy 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: aoai
  name: chatDeploymentName
  sku: { name: 'Standard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-4o-mini', version: '2024-07-18' }
  }
  dependsOn: [ embedDeploy ]
}

resource dataPlane 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-data-${uniq}'
  location: location
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: false, targetPort: 8000 }
      secrets: [
        { name: 'service-secret', value: serviceSecret }
        { name: 'aoai-key', value: aoai.listKeys().key1 }
      ]
    }
    template: {
      containers: [
        {
          name: 'data-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.data_plane.api:app', '--host', '0.0.0.0', '--port', '8000' ]
          env: [
            { name: 'SERVICE_NAME', value: 'data-plane' }
            { name: 'SERVICE_SECRET', secretRef: 'service-secret' }
            { name: 'FF_AZURE_EMBEDDINGS_ENABLED', value: string(enableAzureEmbeddings) }
            { name: 'FF_AZURE_CHAT_ENABLED', value: string(enableAzureChat) }
            { name: 'AZURE_OPENAI_ENDPOINT', value: aoai.properties.endpoint }
            { name: 'AZURE_EMBEDDING_DEPLOYMENT', value: embeddingDeploymentName }
            { name: 'AZURE_CHAT_DEPLOYMENT', value: chatDeploymentName }
            { name: 'AZURE_OPENAI_API_KEY', secretRef: 'aoai-key' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

resource controlPlane 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-control-${uniq}'
  location: location
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: false, targetPort: 8001 }
      secrets: [
        { name: 'service-secret', value: serviceSecret }
        { name: 'decision-key', value: decisionSigningKey }
        { name: 'identity-key', value: identitySecret }
      ]
    }
    template: {
      containers: [
        {
          name: 'control-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.control_plane.api:app', '--host', '0.0.0.0', '--port', '8001' ]
          env: [
            { name: 'SERVICE_NAME', value: 'control-plane' }
            { name: 'SERVICE_SECRET', secretRef: 'service-secret' }
            { name: 'DECISION_SIGNING_KEY', secretRef: 'decision-key' }
            { name: 'IDENTITY_SECRET', secretRef: 'identity-key' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

output dataPlaneFqdn string = dataPlane.properties.configuration.ingress.fqdn
output controlPlaneFqdn string = controlPlane.properties.configuration.ingress.fqdn
output openAiEndpoint string = aoai.properties.endpoint
