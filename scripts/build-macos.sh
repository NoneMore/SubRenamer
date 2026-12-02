#!/bin/sh
set -e
CS_PROJ="../SubRenamer/SubRenamer.csproj"
if [ -z "$SUBRENAMER_MAC_RID" ]; then SUBRENAMER_MAC_RID="osx-arm64 osx-x64"; fi
for rid in $SUBRENAMER_MAC_RID; do
  case "$rid" in
    osx-arm64) arch=arm64 ;;
    osx-x64) arch=amd64 ;;
    *) echo "Unsupported RID: $rid"; exit 1 ;;
  esac
  rm -rf dist/SubRenamer.app
  mkdir -p dist/SubRenamer.app/Contents/Resources dist/SubRenamer.app/Contents/MacOS
  cp resources/App.plist dist/SubRenamer.app/Contents/Info.plist
  cp resources/App.icns dist/SubRenamer.app/Contents/Resources/App.icns
  dotnet publish "$CS_PROJ" -c Release -r "$rid" -o dist/SubRenamer.app/Contents/MacOS
  if [ -f "engines/ffsubsync_bin_macos_$arch" ]; then
    cp "engines/ffsubsync_bin_macos_$arch" dist/SubRenamer.app/Contents/MacOS/ffsubsync_bin
    chmod u+x dist/SubRenamer.app/Contents/MacOS/ffsubsync_bin
  fi
  (cd dist && zip "SubRenamer_macos_$arch.zip" -9 -r SubRenamer.app -x "*/*\.dsym/*")
done
