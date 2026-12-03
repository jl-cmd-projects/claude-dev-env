#!/bin/sh
set -eu

cd "$(dirname "$0")/../../go"
mkdir -p ../bin/native

build_native_hooks() {
    goos=$1
    goarch=$2
    node_platform=$3
    node_arch=$4
    extension=${5:-}
    CGO_ENABLED=0 GOOS="$goos" GOARCH="$goarch" go build -buildvcs=false -trimpath -ldflags='-s -w' \
        -o "../bin/native/cde-hooks-$node_platform-$node_arch$extension" ./cmd/cde-hooks
}

if [ "${1:-}" = --host ]; then
    goos=$(go env GOOS)
    goarch=$(go env GOARCH)
    node_platform=$goos
    node_arch=$goarch
    extension=
    if [ "$goarch" = amd64 ]; then node_arch=x64; fi
    if [ "$goos" = windows ]; then
        node_platform=win32
        extension=.exe
    fi
    build_native_hooks "$goos" "$goarch" "$node_platform" "$node_arch" "$extension"
    exit 0
fi

for goarch in amd64 arm64; do
    node_arch=$goarch
    if [ "$goarch" = amd64 ]; then node_arch=x64; fi
    build_native_hooks linux "$goarch" linux "$node_arch"
    build_native_hooks darwin "$goarch" darwin "$node_arch"
    build_native_hooks windows "$goarch" win32 "$node_arch" .exe
done
