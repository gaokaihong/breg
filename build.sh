#!/bin/zsh
# 编译菜单栏挂件，苹果芯片和英特尔都能用，结果在 dist/BREG.zip。
set -e
cd "${0:A:h}"

# 27 版 SDK 把 @State 做成了宏，命令行工具里没带那个插件；没装 Xcode 时用 26 版的。
sdk=$(ls -d /Library/Developer/CommandLineTools/SDKs/MacOSX26.[0-9]*.sdk(N) | tail -1)
[[ -n "$sdk" ]] || sdk=$(xcrun --show-sdk-path)
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' core/breglib/__init__.py)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bundle="$work/BREG.app/Contents"
mkdir -p "$bundle/MacOS" dist

# 两种芯片同时编
for arch in arm64 x86_64; do
  swiftc -O -swift-version 5 -sdk "$sdk" -target "$arch-apple-macos13.0" app/*.swift -o "$work/$arch" &
done
wait
lipo -create "$work/arm64" "$work/x86_64" -output "$bundle/MacOS/BREG"

cat > "$bundle/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>app.breg.menubar</string>
  <key>CFBundleName</key><string>BREG</string>
  <key>CFBundleExecutable</key><string>BREG</string>
  <key>CFBundleIconFile</key><string>BREG</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
# 程序自己把图标画出来，再切成各种尺寸
iconset="$work/BREG.iconset"
mkdir -p "$iconset" "$bundle/Resources"
"$bundle/MacOS/BREG" --icon "$work/icon.png"
for size in 16 32 128 256 512; do
  sips -z $size $size "$work/icon.png" --out "$iconset/icon_${size}x$size.png" >/dev/null
  sips -z $((size * 2)) $((size * 2)) "$work/icon.png" --out "$iconset/icon_${size}x$size@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o "$bundle/Resources/BREG.icns"
codesign -s - --force "$work/BREG.app" 2>/dev/null
rm -f dist/BREG.zip
ditto -c -k --norsrc --noextattr --keepParent "$work/BREG.app" dist/BREG.zip
echo "已编好 $version：dist/BREG.zip"
