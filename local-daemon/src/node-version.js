export const SUPPORTED_NODE_VERSIONS = '^20.19.0, ^22.12.0, or >=24.0.0'

export const isSupportedNodeVersion = (version = process.versions.node) => {
  const [major, minor] = version.split('.').map(Number)
  return (major === 20 && minor >= 19)
    || (major === 22 && minor >= 12)
    || major >= 24
}

export const unsupportedNodeMessage = (version = process.versions.node) => (
  `Node.js ${version} is not supported by Appium 3.5.2. `
  + `Use Node.js ${SUPPORTED_NODE_VERSIONS}; Node.js 22 LTS is recommended. `
  + 'Activate the supported Node.js version, then reinstall the Local Device Helper.'
)

export const assertSupportedNodeVersion = () => {
  if (!isSupportedNodeVersion()) throw new Error(unsupportedNodeMessage())
}
