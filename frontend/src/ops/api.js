// The restaurant/front-desk screens talk to the same server and the same login (cookie) as the rest of the admin panel.
import { api as base, downloadFile } from '../lib/api'

const PREFIX = '/api/admin/pos'

export const api = {
  get: (p) => base(PREFIX + p),
  post: (p, b) => base(PREFIX + p, { method: 'POST', body: b ?? {} }),
  put: (p, b) => base(PREFIX + p, { method: 'PUT', body: b }),
  patch: (p, b) => base(PREFIX + p, { method: 'PATCH', body: b }),
  del: (p) => base(PREFIX + p, { method: 'DELETE' }),
  download: (path, filename) => downloadFile(PREFIX + path, {}, filename),
}
