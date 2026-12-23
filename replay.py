"""Run from the PR checkout with Python 3 and Swift on PATH."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

base = 'acaf8d5f785b8816cd3cd13c8329bbdeb6769034'
package = Path('packages/LottiePlayer')
sources = package / 'Sources/LottiePlayer'
original = sp.check_output(['git', 'show', f'{base}:packages/LottiePlayer/Sources/LottiePlayer/LottiePlayer.swift']).decode('utf8')
current = (sources / 'LottiePlayer.swift').read_text(encoding='utf8')
native = (sources / 'IsolatedVideoSource.swift').read_text(encoding='utf8')

def fragment(text, a, b):
    return text[text.index(a):text.index(b, text.index(a))]

def export(text, name):
    return fragment(text, 'private final class WebmExportRenderer', 'final class WebmRenderer').replace('WebmExportRenderer', name)

def wiring(text, name):
    block = fragment(text, '                let ' + ('decoder = SoftwareVideoSource(' if name == 'Old' else 'reader = WebmExportReader('), '\n            }')
    return block.replace('WebmExportRenderer', name).replace('animation: self', 'animation: animation').replace('return .ready(', 'return (')

code = r'''
import Foundation
import LottieFrameStorage
struct PlatformColor {}
protocol RenderContainer {
    func render(at frameIndex: Int32, frames: [RenderedFrame], previousFrame: RenderedFrame?) -> RenderedFrame?
    func markFinished()
    func cacheFrame(_ frame: RenderedFrame)
    var fps: Int { get }
    var endFrame: Int32 { get }
}
struct LottieAnimation { let key = 1, size = CGSize(width: 2, height: 1), backingScale = 2 }
protocol RenderedFrame { var pixels: [UInt8]? { get }; var frame: Int32 { get } }
struct RenderedWebmFrame: RenderedFrame {
    let frame: Int32, fps: Int, fromCache: Bool, pixels: [UInt8]?
    init(key: Int, frame: Int32, fps: Int, size: CGSize, pixels: [UInt8], backingScale: Int, fromCache: Bool = false) {
        self.frame = frame; self.fps = fps; self.fromCache = fromCache; self.pixels = pixels
    }
}
final class Atomic<T> {
    var value: T
    init(value: T) { self.value = value }
    func with<R>(_ f: (T) -> R) -> R { f(value) }
    func modify(_ f: (T) -> T) -> T { value = f(value); return value }
}
var trace = [String]()
var steps = [Int]()
var rate = 0
var webmUnpremultiplyAlpha = false
final class LottieFileSupplyment {
    var endFrame: Int32 = 0
    var done = false, hit = false
    var isFinished: Bool { trace.append("finished"); return done }
    func readFrame(frame: Int) -> [UInt8]? { trace.append("cache:\(frame)"); return hit ? [UInt8](repeating: 9, count: 40) : nil }
    func initialize(fps: Int32, startFrame: Int32, endFrame: Int32) { self.endFrame = endFrame; trace.append("record:\(fps):\(endFrame)") }
    func markFinished() { done = true; trace.append("mark") }
    func addFrame(pixels: [UInt8], frame: Int32) { trace.append("store:\(frame):\(pixels)") }
}
struct Sample { let sampleBuffer: Int }
final class SoftwareVideoSource {
    init(path: String, hintVP9: Bool, unpremultiplyAlpha: Bool, reusePixelBuffers: Bool) { trace.append("init:\(path):\(hintVP9):\(unpremultiplyAlpha):\(reusePixelBuffers)") }
    func getFramerate() -> Int { rate }
    func readFrame(maxPts: Double?) -> (Sample?, Double, Double, Bool) {
        trace.append("read"); let code = steps.removeFirst()
        return (code == 0 ? nil : Sample(sampleBuffer: code), 0, 0, false)
    }
    deinit { trace.append("released") }
}
func CMSampleBufferGetImageBuffer(_ s: Int) -> Int? { trace.append("buffer:\(s)"); return s == 1 ? nil : s }
enum MediaDecodePixels {
    static func webm(_ buffer: Int, width: Int, height: Int, bytesPerRow: Int, unpremultiply: Bool, softwareVP9: Bool) -> Data? {
        trace.append("convert:\(width):\(height):\(bytesPerRow):\(unpremultiply):\(softwareVP9)")
        return buffer == 2 ? nil : Data(repeating: 47, count: buffer == 3 ? 39 : buffer == 4 ? 41 : 40)
    }
}
'''
code += fragment(current, 'private final class WebmEndFrame', 'private let webmUnpremultiplyAlpha')
code += fragment(native, 'extension WebmExportReader', 'private final class IsolatedVideoAvailability')
code += export(original, 'Old') + export(current, 'New')
code += '''
func make(_ before: Bool, _ fileSupplyment: LottieFileSupplyment?) -> RenderContainer {
    let animation = LottieAnimation(), path = "fixture"
    let layout = WebmFrameLayout(size: animation.size, backingScale: animation.backingScale) { _, _ in 20 }!
    if before {
''' + wiring(original, 'Old') + '\n    } else {\n' + wiring(current, 'New') + r'''
    }
}
func observe(before: Bool, cache: Int, first: Int, second: Int, finish: Bool, firstIndex: Int32) -> [String] {
    trace = []; steps = [first, second, 5, 0, 1]
    let file: LottieFileSupplyment? = cache == 0 ? nil : LottieFileSupplyment()
    if cache == 4 { file?.endFrame = 7 }
    let renderer = make(before, file)
    for i: Int32 in [firstIndex, 1, 2, 7, 1] {
        file?.hit = cache >= 3 && (i == firstIndex || i == 1)
        if cache == 2 || cache == 3 { file?.done = true }
        if let result = renderer.render(at: i, frames: [], previousFrame: nil) as? RenderedWebmFrame {
            trace.append("frame:\(result.frame):\(result.fps):\(result.fromCache):\(result.pixels!)")
            renderer.cacheFrame(result)
        } else { trace.append("nil") }
        if finish && i == 1 { renderer.markFinished() }
        trace.append("state:\(renderer.fps):\(renderer.endFrame)")
    }
    return trace
}
var count = 0
for fps in [0, 24, 30, 60] {
    rate = fps
    for flag in [false, true] {
        webmUnpremultiplyAlpha = flag
        for cache in 0..<5 {
            for a in 0...5 { for b in 0...5 { for mark in [false, true] { for start: Int32 in [0, 3] {
                let old = observe(before: true, cache: cache, first: a, second: b, finish: mark, firstIndex: start)
                let new = observe(before: false, cache: cache, first: a, second: b, finish: mark, firstIndex: start)
                precondition(old == new, "\(old) vs \(new)")
                count += 1
            }}}}
        }
    }
}
print("identical WebM export traces:",count,"requests:",count * 5)
'''
with tempfile.TemporaryDirectory(prefix='webm-1542-') as temp:
    lab = Path(temp)
    (lab/'Package.swift').write_text('''// swift-tools-version: 5.9
import PackageDescription
let package = Package(name: "Replay", targets: [.target(name: "LottieFrameStorage"), .executableTarget(name: "Replay", dependencies: ["LottieFrameStorage"])])
''',encoding='utf8')
    (lab/'Sources/Replay').mkdir(parents=True)
    (lab/'Sources/Replay/main.swift').write_text(code,encoding='utf8')
    shutil.copytree(package/'Sources/LottieFrameStorage', lab/'Sources/LottieFrameStorage')
    sp.run(['swift', 'run', '--jobs', '3', '-c', 'release', 'Replay'], cwd=lab, check=True)
