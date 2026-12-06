// Keep on-demand catalog and health calls local to the appliance.
// Requests to other containers and private-network peers still use normal networking.
import axios from 'axios'
import { readFile } from 'node:fs/promises'

const catalog = new Map([
  ['https://build-metadata.protomaps.dev/builds.json', '/offline/builds.json'],
])

axios.interceptors.request.use((config) => {
  const url = axios.getUri(config)
  if (catalog.has(url)) {
    config.adapter = async () => ({
      config,
      data: JSON.parse(await readFile(catalog.get(url), 'utf8')),
      headers: {},
      status: 200,
      statusText: 'OK',
    })
  }
  return config
})
