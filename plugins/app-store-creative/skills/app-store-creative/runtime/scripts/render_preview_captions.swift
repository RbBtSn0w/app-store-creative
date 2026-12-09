import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

struct Caption: Decodable {
    let file: String
    let text: String
    let width: Int
    let height: Int
    let fontSize: Double
}

enum CaptionError: Error {
    case invalidFont
    case invalidBitmap
    case overflow
    case missingGlyph
    case writeFailed
}

func render(_ caption: Caption, fontDescriptor: CTFontDescriptor, directory: URL) throws {
    let ink = CGColor(gray: 1, alpha: 1)
    let font = CTFontCreateWithFontDescriptor(fontDescriptor, caption.fontSize, nil)
    let attributes: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): font,
        NSAttributedString.Key(kCTForegroundColorAttributeName as String): ink,
    ]
    guard let bitmap = CGContext(data: nil, width: caption.width, height: caption.height,
                                 bitsPerComponent: 8, bytesPerRow: caption.width * 4,
                                 space: CGColorSpaceCreateDeviceRGB(),
                                 bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        throw CaptionError.invalidBitmap
    }
    let inset = ceil(caption.fontSize * 0.65)
    let width = CGFloat(caption.width)
    let height = CGFloat(caption.height)
    let bounds = CGRect(x: 0, y: 0, width: width, height: height)
    let bubble = CGPath(roundedRect: bounds.insetBy(dx: 1, dy: 1),
                        cornerWidth: inset, cornerHeight: inset, transform: nil)
    let lines = caption.text.components(separatedBy: "\n").map {
        CTLineCreateWithAttributedString(NSAttributedString(string: $0, attributes: attributes))
    }
    bitmap.setFillColor(CGColor(gray: 0.05, alpha: 0.91))
    bitmap.addPath(bubble)
    bitmap.fillPath()
    let lineSpacing = ceil(caption.fontSize * 1.27)
    for (index, line) in lines.enumerated() {
        let inkBounds = CTLineGetBoundsWithOptions(line, .useGlyphPathBounds)
        guard inkBounds.width <= width - 2 * inset, inkBounds.height <= lineSpacing else {
            throw CaptionError.overflow
        }
        let runs = CTLineGetGlyphRuns(line) as! [CTRun]
        for run in runs {
            let runFont = (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] as! CTFont
            guard CTFontCopyPostScriptName(runFont) as String == CTFontCopyPostScriptName(font) as String else {
                throw CaptionError.missingGlyph
            }
            for offset in 0..<CTRunGetGlyphCount(run) {
                var glyph: CGGlyph = 0
                CTRunGetGlyphs(run, CFRange(location: offset, length: 1), &glyph)
                guard glyph != 0 else { throw CaptionError.missingGlyph }
            }
        }
        let centerY = height / 2 + (CGFloat(lines.count - 1) / 2 - CGFloat(index)) * lineSpacing
        bitmap.textPosition = CGPoint(x: width / 2 - inkBounds.midX, y: centerY - inkBounds.midY)
        CTLineDraw(line, bitmap)
    }
    guard let image = bitmap.makeImage(),
          let destination = CGImageDestinationCreateWithURL(
            directory.appendingPathComponent(caption.file).absoluteURL as CFURL,
            UTType.png.identifier as CFString, 1, nil) else {
        throw CaptionError.writeFailed
    }
    CGImageDestinationAddImage(destination, image, nil)
    guard CGImageDestinationFinalize(destination) else { throw CaptionError.writeFailed }
}

do {
    let arguments = CommandLine.arguments
    guard arguments.count == 3,
          let fonts = CTFontManagerCreateFontDescriptorsFromURL(URL(fileURLWithPath: arguments[1]) as CFURL)
            as? [CTFontDescriptor],
          let font = fonts.first else { throw CaptionError.invalidFont }
    let output = URL(fileURLWithPath: arguments[2], isDirectory: true)
    let captions = try JSONDecoder().decode([Caption].self, from: FileHandle.standardInput.readDataToEndOfFile())
    for caption in captions {
        try render(caption, fontDescriptor: font, directory: output)
    }
} catch {
    FileHandle.standardError.write(Data("Could not rasterize captions: \(error)\n".utf8))
    exit(2)
}
