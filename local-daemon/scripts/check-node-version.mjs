import { isSupportedNodeVersion, unsupportedNodeMessage } from '../src/node-version.js'

if (!isSupportedNodeVersion()) {
  console.error(unsupportedNodeMessage())
  process.exit(1)
}
