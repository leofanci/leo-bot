import CryptoKit
import Foundation

// Leo Bot Browser Access: reads one small file for Leo Bot's server and quits. macOS guards the
// folders of Chrome and Brave, and gives access per app. This app is the one the owner allows, so
// neither Python nor a bot's commands get that access.
//
// It reads only DevToolsActivePort (a port and a path) in the fixed folders below, never writes to
// disk, and answers only a listener on this Mac that proves it holds this home's login token
// (run/auth-token). The home is the one recorded when the app was built, never one from the caller.
// The other side is dashboard/browser_access.py.
//
// Arguments: the listener's port, and its random nonce.

let folders = ["Google/Chrome", "Google/Chrome Canary", "BraveSoftware/Brave-Browser", "Chromium"]
let waitSeconds = 5

func homePath() -> String {
    if let f = Bundle.main.path(forResource: "leobot-home", ofType: nil),
       let h = (try? String(contentsOfFile: f, encoding: .utf8))?
           .trimmingCharacters(in: .whitespacesAndNewlines), h.hasPrefix("/") { return h }
    return (NSHomeDirectory() as NSString).appendingPathComponent(".leobot")
}

// Refuses a token file that is a symlink, not ours, or readable by group/other.
func readToken() -> String {
    let file = (homePath() as NSString).appendingPathComponent("run/auth-token")
    var st = stat()
    guard lstat(file, &st) == 0, (st.st_mode & S_IFMT) == S_IFREG, st.st_uid == getuid(),
          (st.st_mode & 0o077) == 0 else { return "" }
    return (try? String(contentsOfFile: file, encoding: .utf8))?
        .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
}

func mac(_ token: String, _ text: String) -> String {
    HMAC<SHA256>.authenticationCode(for: Data(text.utf8), using: SymmetricKey(data: Data(token.utf8)))
        .map { String(format: "%02x", $0) }.joined()
}

// One line from the socket, without its newline. nil when it is too long, late or cut short.
func readLine(_ fd: Int32, max: Int) -> String? {
    var bytes = [UInt8](), one: UInt8 = 0
    while bytes.count <= max {
        guard read(fd, &one, 1) == 1 else { return nil }
        if one == 10 { return String(bytes: bytes, encoding: .utf8) }
        bytes.append(one)
    }
    return nil
}

// {"text": "<port>\n<path>"}, {"refused": true}, or nil when there is nothing usable.
func lookUp(_ folder: String) -> [String: Any]? {
    let path = NSHomeDirectory() + "/Library/Application Support/" + folder + "/DevToolsActivePort"
    let fd = open(path, O_RDONLY | O_NOFOLLOW)
    if fd < 0 { return errno == EPERM || errno == EACCES ? ["refused": true] : nil }
    defer { close(fd) }
    var buf = [UInt8](repeating: 0, count: 256)
    let n = read(fd, &buf, buf.count)
    if n < 0 { return errno == EPERM || errno == EACCES ? ["refused": true] : nil }
    let lines = String(decoding: buf[0..<n], as: UTF8.self).components(separatedBy: "\n")
    // Only what the file should hold ever leaves this app.
    guard lines.count >= 2, lines[0].range(of: "^[0-9]{1,5}$", options: .regularExpression) != nil,
          lines[1].range(of: "^/devtools/browser/[A-Za-z0-9-]+$", options: .regularExpression) != nil
    else { return nil }
    return ["text": lines[0] + "\n" + lines[1]]
}

let args = CommandLine.arguments
guard args.count == 3, let port = UInt16(args[1]), port > 0,
      args[2].range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil else { exit(2) }
let nonce = args[2], token = readToken()
if token.isEmpty { exit(3) }

let sock = socket(AF_INET, SOCK_STREAM, 0)
if sock < 0 { exit(4) }
var limit = timeval(tv_sec: waitSeconds, tv_usec: 0), on: Int32 = 1
setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &limit, socklen_t(MemoryLayout<timeval>.size))
setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &limit, socklen_t(MemoryLayout<timeval>.size))
setsockopt(sock, SOL_SOCKET, SO_NOSIGPIPE, &on, socklen_t(MemoryLayout<Int32>.size))
var addr = sockaddr_in()
addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
addr.sin_family = sa_family_t(AF_INET)
addr.sin_port = port.bigEndian
addr.sin_addr.s_addr = inet_addr("127.0.0.1")
let connected = withUnsafePointer(to: &addr) {
    $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(sock, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
}
if connected != 0 { exit(4) }

// The listener speaks first. Its port is part of the proof, so nobody can pass on a proof made
// for another listener.
guard let proof = readLine(sock, max: 64), proof == mac(token, "leobot-browser-ask:\(port):\(nonce)") else { exit(5) }
var found = [String: Any]()
for f in folders { if let got = lookUp(f) { found[f] = got } }
guard let json = try? JSONSerialization.data(withJSONObject: found),
      let body = String(data: json, encoding: .utf8) else { exit(6) }
let reply = Array((mac(token, "leobot-browser-reply:\(port):\(nonce):\(body)") + " " + body + "\n").utf8)
var sent = 0
while sent < reply.count {
    let n = reply[sent...].withUnsafeBytes { write(sock, $0.baseAddress, $0.count) }
    if n <= 0 { exit(7) }
    sent += n
}
close(sock)
