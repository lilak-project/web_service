// The browser window nearest the front, for a capture of just that window (`screencapture -l<id>`).
//   osascript -l JavaScript app/front_window.js   →   "<window id> <x>,<y>,<w>,<h> <app>" (points), or "" if none
// Windows come front to back (CGWindowListCopyWindowInfo); the first normal-layer window of a browser
// app wins, so the portal's command-mode `s` (pressed in the browser, which is then in front) gets that
// window (routers/captures.py). Reading owners needs no permission; taking the picture needs macOS
// Screen Recording.
ObjC.import('CoreGraphics')
const BROWSERS = ['Safari', 'Google Chrome', 'Chromium', 'Arc', 'Firefox', 'Microsoft Edge', 'Brave Browser',
  'Vivaldi', 'Opera', 'Orion', 'Zen', 'Claude']
function run() {
  const list = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(
    $.kCGWindowListOptionOnScreenOnly | $.kCGWindowListExcludeDesktopElements, $.kCGNullWindowID))) || []
  const w = list.find((x) => x.kCGWindowLayer === 0 && BROWSERS.includes(x.kCGWindowOwnerName)
    && ((x.kCGWindowBounds || {}).Width || 0) > 200)
  const b = (w && w.kCGWindowBounds) || {}
  return w ? `${w.kCGWindowNumber} ${b.X},${b.Y},${b.Width},${b.Height} ${w.kCGWindowOwnerName}` : ''
}
