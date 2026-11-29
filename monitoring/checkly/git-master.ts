import { Buffer } from 'node:buffer'
import type { APIRequestContext } from '@playwright/test'
import { MASTER_REF } from './monitor-settings.js'

const MIME = 'application/x-git-upload-pack-advertisement'
const SERVICE = Buffer.from('001e# service=git-upload-pack\n0000')
const REF = /^([0-9a-f]{40}) (HEAD|refs\/[^\x00-\x20]+)(?:\0[^\r\n]*)?\n?$/

// Git protocol v0 advertises refs as byte-counted packets after the service header.
function readMaster(advertisement: Buffer): string {
  if (!advertisement.subarray(0, SERVICE.length).equals(SERVICE)) {
    throw new Error('missing git-upload-pack v0 service header')
  }
  let master: string | undefined
  let offset = SERVICE.length
  while (offset + 4 <= advertisement.length) {
    const lengthHex = advertisement.toString('latin1', offset, offset + 4)
    if (lengthHex === '0000') {
      if (offset + 4 !== advertisement.length) throw new Error('unexpected bytes after final flush packet')
      if (!master) throw new Error(`missing ${MASTER_REF}`)
      return master
    }
    if (!/^[0-9a-f]{4}$/i.test(lengthHex)) throw new Error(`invalid packet length ${JSON.stringify(lengthHex)}`)
    const length = Number.parseInt(lengthHex, 16)
    if (length <= 4 || length > 65520 || offset + length > advertisement.length) {
      throw new Error(`invalid or truncated packet at byte ${offset} (length ${length})`)
    }
    const ref = REF.exec(advertisement.toString('utf8', offset + 4, offset + length))
    if (!ref) throw new Error(`invalid ref record at byte ${offset}`)
    if (ref[2] === MASTER_REF) {
      if (master) throw new Error(`duplicate ${MASTER_REF}: ${master} and ${ref[1]}`)
      if (ref[1] === '0'.repeat(40)) throw new Error(`invalid zero SHA for ${MASTER_REF}`)
      master = ref[1]
    }
    offset += length
  }
  throw new Error('missing final flush packet')
}

export async function fetchMaster(request: APIRequestContext, url: string): Promise<string> {
  try {
    const response = await request.get(url, {
      headers: { Accept: MIME, 'Cache-Control': 'no-cache, no-store' },
      maxRedirects: 0,
    })
    if (response.status() !== 200) throw new Error(`expected HTTP 200, received HTTP ${response.status()}`)
    const contentType = response.headers()['content-type']
    if (contentType?.split(';')[0].trim().toLowerCase() !== MIME) {
      throw new Error(`expected Content-Type ${MIME}, received ${contentType}`)
    }
    return readMaster(await response.body())
  } catch (error) {
    throw new Error(`Cannot determine GitHub master SHA from ${url}: ${error instanceof Error ? error.message : String(error)}`)
  }
}
