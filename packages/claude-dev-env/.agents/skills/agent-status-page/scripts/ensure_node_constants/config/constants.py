"""Configuration constants for the Node.js check."""

DISTRIBUTION_ROOT = "https://nodejs.org/dist"
RELEASE_INDEX_URL = f"{DISTRIBUTION_ROOT}/index.json"
CHECKSUM_FILE_NAME = "SHASUMS256.txt"
DOWNLOAD_TIMEOUT_SECONDS = 120
VERSION_TIMEOUT_SECONDS = 20
NODE_COMMAND = "node"
WINDOWS_SYSTEM = "Windows"
WINDOWS_NODE_FILE_NAME = "node.exe"
WINDOWS_DOWNLOAD_TEMPLATE = "win-{architecture}/node.exe"
ARCHIVE_TEMPLATE = "node-{version}-{system}-{architecture}.tar.gz"
ARCHIVE_MEMBER_TEMPLATE = "node-{version}-{system}-{architecture}/bin/node"
ALL_ARCHIVE_SYSTEMS = {"Linux": "linux", "Darwin": "darwin"}
ALL_ARCHITECTURES = {
    "amd64": "x64",
    "x86_64": "x64",
    "arm64": "arm64",
    "aarch64": "arm64",
}
ALL_INSTALL_DIRECTORY_PARTS = (".local", "bin")
EXECUTABLE_MODE = 0o755
PARTIAL_FILE_SUFFIX = ".partial"
UNSUPPORTED_MACHINE_TEMPLATE = "nodejs.org has no build this check can install for {system} on {machine}"
MISSING_CHECKSUM_TEMPLATE = "nodejs.org lists no checksum for {file_name}"
WRONG_CHECKSUM_TEMPLATE = "{file_name} does not match the checksum nodejs.org lists, so it was not installed"
MISSING_MEMBER_TEMPLATE = "{file_name} holds no node program"
FAILURE_TEMPLATE = "Node.js is missing and was not installed: {reason}"
