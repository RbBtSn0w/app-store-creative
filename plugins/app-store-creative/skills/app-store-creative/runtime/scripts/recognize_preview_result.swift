import Foundation
import Vision

do {
    let arguments = CommandLine.arguments
    let language = arguments[1]
    let recognized = try arguments.dropFirst(2).map { input -> [String] in
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = [language]
        let handler = VNImageRequestHandler(url: URL(fileURLWithPath: input))
        try handler.perform([request])
        return (request.results ?? []).compactMap {
            guard let candidate = $0.topCandidates(1).first, candidate.confidence >= 0.60 else { return nil }
            return candidate.string
        }
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(recognized))
} catch {
    let diagnostic = error as NSError
    FileHandle.standardError.write(Data("Vision region check: \(diagnostic.domain) \(diagnostic.code)\n".utf8))
    exit(2)
}
