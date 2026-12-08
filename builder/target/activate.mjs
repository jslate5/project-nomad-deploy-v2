// Run inside the pinned Command Center image after its migrations and seeders.
import 'reflect-metadata'
import { Ignitor } from '@adonisjs/core'
import { readFile } from 'node:fs/promises'
import { basename, join } from 'node:path'
import { DateTime } from 'luxon'
import Docker from 'dockerode'

const appRoot = new URL('./', import.meta.url)
const app = new Ignitor(appRoot, {
  importer: (file) => import(file.startsWith('.') ? new URL(file, appRoot).href : file),
}).createApp('console')
app.booting(() => import('#start/env'))
const offline = async (name) => JSON.parse(await readFile(join('/offline', name), 'utf8'))

async function registerContent(inventory) {
  const { default: CollectionManifest } = await import('#models/collection_manifest')
  const { default: WikipediaSelection } = await import('#models/wikipedia_selection')
  const { default: InstalledResource } = await import('#models/installed_resource')
  const { CollectionManifestService } = await import('#services/collection_manifest_service')
  const { KiwixLibraryService } = await import('#services/kiwix_library_service')
  const edition = inventory.selection?.wikipedia ?? (inventory.wikipedia ? 'all-maxi' : null)
  for (const [type, file] of Object.entries({
    zim_categories: 'kiwix-categories.json', maps: 'maps.json', wikipedia: 'wikipedia.json',
  })) {
    const spec = await offline(file)
    if (type === 'wikipedia' && edition) {
      const option = spec.options.find(({ id }) => id === edition)
      Object.assign(option, {
        version: inventory.wikipedia.version, url: inventory.wikipedia.url,
        size_mb: Math.ceil(inventory.wikipedia.bytes / 1e6),
      })
    }
    if (type === 'zim_categories' && inventory.selection?.groups.includes('library') && !inventory.drug_parts.length) {
      for (const category of spec.categories) {
        for (const tier of category.tiers) {
          tier.resources = tier.resources.filter(({ id }) => id !== 'openfda-drug-labels')
        }
      }
    }
    await CollectionManifest.updateOrCreate({ type }, {
      spec_version: spec.spec_version, spec_data: spec, fetched_at: DateTime.now(),
    })
  }

  if (edition) {
    const filename = basename(inventory.wikipedia.destination)
    const selection = { option_id: edition, url: inventory.wikipedia.url, filename, status: 'installed' }
    const previous = await WikipediaSelection.query().first()
    if (previous) await previous.merge(selection).save()
    else await WikipediaSelection.create(selection)
  }

  if (inventory.zim_count) {
    const library = new KiwixLibraryService()
    await library.ensureLibraryXmlHealthy()
    let books = await library.getBookCount()
    if (books !== inventory.zim_count) books = await library.rebuildFromDisk()
    if (books !== inventory.zim_count) throw new Error(`Registered ${books} of ${inventory.zim_count} Kiwix archives`)
  }
  if (inventory.zim_count || inventory.planet) {
    const reconciliation = await new CollectionManifestService().reconcileFromFilesystem()
    const curated = inventory.zim_count - Number(Boolean(edition))
    if (reconciliation.zim !== curated) {
      throw new Error(`Registered ${reconciliation.zim} of ${curated} curated ZIMs in Command Center`)
    }
  }
  const planet = inventory.planet
  if (planet) {
    await InstalledResource.updateOrCreate({ resource_type: 'map', resource_id: 'planet' }, {
      version: planet.version, url: planet.url, file_path: join('/app/storage/maps/pmtiles', planet.name),
      file_size_bytes: planet.bytes, installed_at: DateTime.now(),
    })
  }
}

async function ensureApps(inventory) {
  const docker = new Docker({ socketPath: '/var/run/docker.sock' })
  const { default: Service } = await import('#models/service')
  const { SERVICE_NAMES } = await import('./constants/service_names.js')
  // Use the release's published commands, volume mounts and web ports. These
  // containers are tracked by NOMAD under its usual names and network.
  const keys = ['CYBERCHEF', 'FLATNOTES']
  if (inventory.zim_count) keys.push('KIWIX')
  if (Object.keys(inventory.models).length) keys.push('QDRANT', 'OLLAMA')
  if (inventory.channel) keys.push('KOLIBRI_GEN2')
  for (const key of keys) {
    const name = SERVICE_NAMES[key]
    const service = await Service.findByOrFail('service_name', name)
    if (!Object.hasOwn(inventory.images, service.container_image)) {
      throw new Error(`${name} references an image outside the lock`)
    }
    const image = await docker.getImage(service.container_image).inspect()
    let container = docker.getContainer(name)
    let existing
    try {
      existing = await container.inspect()
    } catch (error) {
      if (error.statusCode !== 404) throw error
    }
    if (existing && (existing.Image !== image.Id || existing.Config.Labels?.['io.project-nomad.managed'] !== 'true')) {
      throw new Error(`Unexpected existing container ${name}`)
    }
    if (!existing) {
      const config = typeof service.container_config === 'string'
        ? JSON.parse(service.container_config)
        : structuredClone(service.container_config)
      if (key === 'OLLAMA') config.Env = [...(config.Env ?? []), 'OLLAMA_NO_CLOUD=1']
      const ports = config.HostConfig.PortBindings
      if (key === 'QDRANT' || key === 'OLLAMA') {
        for (const bindings of Object.values(ports)) {
          for (const binding of bindings) binding.HostIp = '127.0.0.1'
        }
      }
      config.HostConfig.LogConfig = { Type: 'json-file', Config: { 'max-size': '10m', 'max-file': '3' } }
      container = await docker.createContainer({
        ...config,
        name,
        Image: service.container_image,
        ...(service.container_command ? { Cmd: service.container_command.split(' ') } : {}),
        Labels: { 'com.docker.compose.project': 'project-nomad-managed', 'io.project-nomad.managed': 'true' },
        NetworkingConfig: { EndpointsConfig: { 'project-nomad_default': {} } },
      })
    }
    if (!existing?.State.Running) await container.start()
    await service.merge({ installed: true, installation_status: 'idle', auto_update_enabled: false }).save()
    console.log(`Started ${name} from ${service.container_image}`)
  }
}

async function indexDrugReference(parts) {
  const { default: KVStore } = await import('#models/kv_store')
  const { DrugReferenceService } = await import('#services/drug_reference_service')
  const { IngestDrugDataJob } = await import('#jobs/ingest_drug_data_job')
  const { STORAGE_BASE } = await import('#jobs/download_drug_data_job')
  const ingest = new IngestDrugDataJob()
  const reference = new DrugReferenceService()
  const release = parts[0].version
  for (const [index, part] of parts.entries()) {
    const name = basename(part.destination)
    const key = `offline.drug.${release}.${name}`
    if (await KVStore.getValue(key)) continue
    // The pinned job uses the same ZIP parser, mapper and idempotent upserts
    // when driven synchronously. Persist success per partition in MySQL.
    const progress = { updateData: async () => {}, updateProgress: async () => {} }
    const result = await ingest.streamIngestPart(progress, join(STORAGE_BASE, name), index, parts.length, 0, 0)
    if (result.recordsIngested === 0) throw new Error(`No drug labels ingested from ${name}`)
    await KVStore.setValue(key, JSON.stringify(result))
    console.log(`Indexed ${name}`, result)
  }
  const results = await reference.search('ibuprofen', { limit: 1 })
  if (!results.length) throw new Error('Offline drug label search returned no result')
  await reference.recordInstalledRow({
    version: release, collectionRef: parts[0].memberships[0],
    fileSizeBytes: parts.reduce((bytes, part) => bytes + part.bytes, 0),
  })
  await KVStore.setValue('drugReference.lastUpdatedExportDate', release)
}

try {
  await app.init()
  await app.boot()
  await app.start(() => {})
  const inventory = await offline('inventory.json')
  await registerContent(inventory)
  await ensureApps(inventory)
  if (inventory.drug_parts.length) await indexDrugReference(inventory.drug_parts)
} finally {
  await app.terminate()
}
