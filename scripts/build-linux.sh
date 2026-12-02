#!/bin/sh
set -e

mkdir -p dist/SubRenamer
dotnet publish ../SubRenamer/SubRenamer.csproj -c Release -r linux-x64 -o dist/SubRenamer

if command -v upx >/dev/null 2>&1; then
  upx -fq dist/SubRenamer/SubRenamer dist/SubRenamer/*.so
fi

chmod u+x dist/SubRenamer/SubRenamer
cp resources/App.desktop.template dist/SubRenamer/SubRenamer.desktop.template
cp resources/App.icns dist/SubRenamer/SubRenamer.icns

if [ -f engines/ffsubsync_bin_linux_amd64 ]; then
  cp engines/ffsubsync_bin_linux_amd64 dist/SubRenamer/ffsubsync_bin
  chmod u+x dist/SubRenamer/ffsubsync_bin
fi
cd dist
tar -zcvf SubRenamer_linux_amd64.tar.gz --exclude="*/*.dbg" SubRenamer
