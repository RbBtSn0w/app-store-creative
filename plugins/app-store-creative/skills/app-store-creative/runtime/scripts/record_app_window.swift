import AppKit
import AVFoundation
import CoreGraphics
import CoreVideo
import Foundation
import ScreenCaptureKit

struct CaptureError: Error, CustomStringConvertible {
    let description: String
}

private struct FrameCueRegion: Decodable {
    let region: [Int]
    let before: Data
    let after: Data

    func compare(_ base: UnsafePointer<UInt8>, stride: Int) -> (before: Bool, after: Bool) {
        let (x, y, width, height) = (region[0], region[1], region[2], region[3])
        var beforeDistance = 0
        var afterDistance = 0
        var separation = 0
        for row in 0..<16 {
            for column in 0..<32 {
                var luma = 0
                for dy in [1, 3] {
                    for dx in [1, 3] {
                        let pixelY = y + (4 * row + dy) * height / 64
                        let pixelX = x + (4 * column + dx) * width / 128
                        let offset = pixelY * stride + pixelX * 4
                        luma += (77 * Int(base[offset + 2]) + 150 * Int(base[offset + 1])
                                 + 29 * Int(base[offset])) >> 8
                    }
                }
                let sample = luma / 4
                let index = row * 32 + column
                let original = Int(before[index])
                let expected = Int(after[index])
                beforeDistance += abs(sample - original)
                afterDistance += abs(sample - expected)
                separation += abs(original - expected)
            }
        }
        let tolerance = max(2 * 512, separation / 3)
        return (beforeDistance <= tolerance && afterDistance - beforeDistance >= separation / 2,
                afterDistance <= tolerance && beforeDistance - afterDistance >= separation / 2)
    }
}

private struct FrameCue: Decodable {
    let id: String
    let checkpoint: String
    let regions: [FrameCueRegion]
}

@available(macOS 15.0, *)
private final class FrameCueObserver: NSObject, SCStreamOutput {
    private let cues: [FrameCue]
    private let width: Int
    private let height: Int
    private let nanosPerTick: Double
    private var current = 0
    private var sawBefore = false

    init(data: Any, width: Int, height: Int) throws {
        self.width = width
        self.height = height
        cues = try JSONDecoder().decode([FrameCue].self, from: JSONSerialization.data(withJSONObject: data))
        for cue in cues {
            for mark in cue.regions {
                let r = mark.region
                guard r.count == 4, r[0] >= 0, r[0] < width, r[1] >= 0, r[1] < height,
                      r[2] > 0, r[2] <= width - r[0], r[3] > 0, r[3] <= height - r[1],
                      mark.before.count == 512, mark.after.count == 512 else {
                    throw CaptureError(description: "Invalid frame cue geometry or signature")
                }
            }
        }
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        nanosPerTick = Double(info.numer) / Double(info.denom)
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, current < cues.count,
              let attachments = (CMSampleBufferGetSampleAttachmentsArray(buffer, createIfNecessary: false)
                                 as? [[SCStreamFrameInfo: Any]])?.first,
              attachments[.status] as? Int == SCFrameStatus.complete.rawValue,
              let ticks = attachments[.displayTime] as? UInt64,
              let image = buffer.imageBuffer, CVPixelBufferGetPixelFormatType(image) == kCVPixelFormatType_32BGRA,
              CVPixelBufferGetWidth(image) == width, CVPixelBufferGetHeight(image) == height else { return }
        let received = Double(DispatchTime.now().uptimeNanoseconds)
        let wallMillis = Date().timeIntervalSince1970 * 1000
        let display = Double(ticks) * nanosPerTick
        guard display > 0, received - display >= -2_000_000, received - display < 1_000_000_000,
              CVPixelBufferLockBaseAddress(image, .readOnly) == kCVReturnSuccess else { return }
        defer { CVPixelBufferUnlockBaseAddress(image, .readOnly) }
        guard let pixels = CVPixelBufferGetBaseAddress(image)?.assumingMemoryBound(to: UInt8.self) else { return }
        let cue = cues[current]
        let stride = CVPixelBufferGetBytesPerRow(image)
        let matches = cue.regions.map { $0.compare(pixels, stride: stride) }
        if matches.allSatisfy({ $0.before }) {
            sawBefore = true
        }
        guard sawBefore, matches.allSatisfy({ $0.after }) else { return }
        let shownAt = wallMillis - (received - display) / 1_000_000
        let measurement: [String: Any] = [
            "step": cue.id, "checkpoint": cue.checkpoint,
            "displayUptimeMs": Int64((display / 1_000_000).rounded()),
            "displayUnixMs": Int64(shownAt.rounded()),
            "observedUnixMs": Int64((Date().timeIntervalSince1970 * 1000).rounded())
        ]
        if let json = try? JSONSerialization.data(withJSONObject: measurement, options: [.sortedKeys]) {
            fputs("FRAME_CUE \(String(decoding: json, as: UTF8.self))\n", stderr)
            fflush(stderr)
        }
        current += 1
        sawBefore = false
    }
}

final class RecordingDelegate: NSObject, SCRecordingOutputDelegate {
    private let lock = NSLock()
    private var completion: Result<Void, Error>?
    private var start: UInt64?
    func recordingOutputDidStartRecording(_ output: SCRecordingOutput) {
        lock.lock()
        start = DispatchTime.now().uptimeNanoseconds
        lock.unlock()
        fputs("RECORDING_STARTED\n", stderr)
        fflush(stderr)
    }
    func recordingOutput(_ output: SCRecordingOutput, didFailWithError error: Error) {
        lock.lock(); defer { lock.unlock() }
        completion = .failure(error)
    }
    func recordingOutputDidFinishRecording(_ output: SCRecordingOutput) {
        lock.lock(); defer { lock.unlock() }
        if completion == nil { completion = .success(()) }
    }
    func result() -> Result<Void, Error>? {
        lock.lock(); defer { lock.unlock() }
        return completion
    }
    func startTime() -> UInt64? {
        lock.lock(); defer { lock.unlock() }
        return start
    }
}

@available(macOS 15.0, *)
func waitForStop(_ delegate: RecordingDelegate, limit: Double, flag: String) async throws -> [String: Any] {
    let readinessDeadline = DispatchTime.now().uptimeNanoseconds + 15_000_000_000
    while delegate.startTime() == nil {
        if let result = delegate.result() { try result.get() }
        guard DispatchTime.now().uptimeNanoseconds < readinessDeadline else {
            throw CaptureError(description: "Recording did not report readiness within 15 seconds")
        }
        try await Task.sleep(nanoseconds: 25_000_000)
    }
    guard let start = delegate.startTime() else {
        throw CaptureError(description: "Recording readiness was lost")
    }
    while true {
        if let result = delegate.result() {
            try result.get()
            throw CaptureError(description: "Capture ended before the requested stop")
        }
        let elapsed = Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000_000
        if elapsed >= limit { return ["duration": limit, "stop_reason": "deadline"] }
        if elapsed > 0, FileManager.default.fileExists(atPath: flag) {
            return ["duration": elapsed, "stop_reason": "requested"]
        }
        try await Task.sleep(nanoseconds: 25_000_000)
    }
}

@available(macOS 15.0, *)
@MainActor
func run() async throws {
    _ = NSApplication.shared
    let args = Array(CommandLine.arguments.dropFirst())
    guard args.count >= 2 else { throw CaptureError(description: "Expected --list <bundle-id> or --record <plan.json>") }
    guard CGPreflightScreenCaptureAccess() else {
        throw CaptureError(description: "Screen Recording permission is unavailable. Enable it for the invoking terminal/host in System Settings, then retry; no permission prompt was requested.")
    }
    let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
    if args[0] == "--list" {
        let windows = content.windows.filter { $0.owningApplication?.bundleIdentifier == args[1] }
        let rows: [[String: Any]] = windows.map {
            ["window_id": $0.windowID, "bundle_id": args[1], "title": $0.title ?? "",
             "owner_pid": $0.owningApplication?.processID ?? 0,
             "width": $0.frame.width, "height": $0.frame.height]
        }
        let data = try JSONSerialization.data(withJSONObject: rows, options: [.sortedKeys])
        print(String(decoding: data, as: UTF8.self))
        return
    }
    guard args[0] == "--record",
          let plan = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[1]))) as? [String: Any],
          let bundleID = plan["bundle_id"] as? String,
          let windowID = plan["window_id"] as? Int,
          let destination = plan["output"] as? String,
          let duration = plan["duration"] as? Double,
          let width = plan["width"] as? Int, let height = plan["height"] as? Int,
          let fps = plan["fps"] as? Int,
          plan["capture_scope"] as? String == "window", plan["include_cursor"] as? Bool == false,
          plan["capture_audio"] == nil || plan["capture_audio"] is Bool,
          duration.isFinite, duration > 0, duration <= 3600,
          width > 0, width <= 7680, height > 0, height <= 7680, fps > 0, fps <= 60 else {
        throw CaptureError(description: "Invalid bounded window recording plan")
    }
    guard let window = content.windows.first(where: {
        Int($0.windowID) == windowID && $0.owningApplication?.bundleIdentifier == bundleID
    }) else { throw CaptureError(description: "Selected window no longer belongs to the requested application; select a current window ID") }
    if let ownerPID = plan["owner_pid"] as? Int,
       window.owningApplication.map({ Int($0.processID) }) != ownerPID {
        throw CaptureError(description: "The selected window owner changed after preflight. Select the current window and retry.")
    }
    guard !FileManager.default.fileExists(atPath: destination) else {
        throw CaptureError(description: "Refusing to overwrite recording")
    }
    let config = SCStreamConfiguration()
    config.width = width; config.height = height
    let captureAudio = plan["capture_audio"] as? Bool ?? true
    config.showsCursor = false; config.capturesAudio = captureAudio; config.scalesToFit = true
    config.minimumFrameInterval = CMTime(value: 1, timescale: Int32(fps))
    let delegate = RecordingDelegate()
    let outputConfig = SCRecordingOutputConfiguration()
    outputConfig.outputURL = URL(fileURLWithPath: destination)
    outputConfig.videoCodecType = .h264; outputConfig.outputFileType = .mov
    let recording = SCRecordingOutput(configuration: outputConfig, delegate: delegate)
    let observer: FrameCueObserver?
    if let cues = plan["frame_cues"] {
        observer = try FrameCueObserver(data: cues, width: width, height: height)
        config.pixelFormat = kCVPixelFormatType_32BGRA
    } else {
        observer = nil
    }
    let stream = SCStream(filter: SCContentFilter(desktopIndependentWindow: window), configuration: config, delegate: nil)
    if let observer {
        try stream.addStreamOutput(observer, type: .screen, sampleHandlerQueue: DispatchQueue(label: "creative.frame-cues"))
    }
    try stream.addRecordingOutput(recording)
    try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
        stream.startCapture { error in
            if let error { continuation.resume(throwing: error) } else { continuation.resume() }
        }
    }
    let completion: [String: Any]?
    if args.count == 3 {
        completion = try await waitForStop(delegate, limit: duration, flag: args[2])
    } else {
        try await Task.sleep(nanoseconds: UInt64(duration * 1_000_000_000))
        completion = nil
    }
    // End recording before stream shutdown so shutdown latency is not encoded.
    try stream.removeRecordingOutput(recording)
    try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
        stream.stopCapture { error in
            if let error { continuation.resume(throwing: error) } else { continuation.resume() }
        }
    }
    for _ in 0..<100 {
        if let result = delegate.result() {
            try result.get()
            fputs("RECORDING_FINISHED\n", stderr)
            if let completion {
                let data = try JSONSerialization.data(withJSONObject: completion, options: [.sortedKeys])
                print(String(decoding: data, as: UTF8.self))
            }
            return
        }
        try await Task.sleep(nanoseconds: 100_000_000)
    }
    throw CaptureError(description: "Recording did not finalize within 10 seconds")
}

do {
    if #available(macOS 15.0, *) { try await run() }
    else { throw CaptureError(description: "Native window recording requires macOS 15 or newer") }
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(2)
}
