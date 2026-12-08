// Keep on-demand catalog and health calls local to the appliance.
// Requests to other containers and private-network peers still use normal networking.
import axios from 'axios'
import { readFile } from 'node:fs/promises'

const mapCatalogUrl = 'https://build-metadata.protomaps.dev/builds.json'

axios.interceptors.request.use((config) => {
  const url = axios.getUri(config)
  if (url === mapCatalogUrl) {
    config.adapter = async () => {
      let data = []
      try {
        data = JSON.parse(await readFile('/offline/builds.json', 'utf8'))
      } catch (error) {
        if (error.code !== 'ENOENT') throw error
      }
      return { config, data, headers: {}, status: 200, statusText: 'OK' }
    }
  }
  return config
})
