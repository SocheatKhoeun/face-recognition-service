# Mobile Integration Guide — Face Scan & Liveness

For iOS / Android developers adding face registration, face verification and the
**active liveness scan** (blink, turn, smile, look up) to an app.

Backend teams: see [service-integration.md](service-integration.md).

---

## 1. Architecture — the app never calls the face service directly

```
 Mobile app ──(your login/session)──▶ Your backend ──(X-API-Key)──▶ Face service
```

- The face service uses **one shared secret**, `X-API-Key`. Anything shipped in an app can be
  extracted, so **never put the API key in the app**.
- The app calls **your backend** (authenticated as the logged-in user). Your backend adds the
  key, forwards the request, and decides what the result means.
- The request and response bodies below are what the face service sends. Your backend may pass
  them through unchanged, which is what this guide assumes, or wrap them. Paths are shown as the
  face-service paths. Replace them with your backend's proxy paths.

---

## 2. Flows

There are two ways to send the face. The paths are the same; the version differs:

| | Face comes from | Send |
|---|---|---|
| **v2** (recommended) `/api/v2/embed`, `/api/v2/verify` | the active liveness scan (§4) | `liveness_token` (+ `user_id`), **no photo** |
| **v1** `/api/v1/embed`, `/api/v1/verify` | a selfie photo | photo (+ `user_id`), no token; only passive liveness (§3) |

### Register a face (enrolment)

```
1. Active liveness scan                 → liveness_token        §4
2. POST /api/v2/embed  user_id + liveness_token        (no photo)
   → "User registered" / "User face updated", liveness_token_verified: true
```

### Verify a face (login, approve an action)

```
1. Active liveness scan                 → liveness_token        §4
2. POST /api/v2/verify  liveness_token + user_id        (no photo)
   → match: true/false
```

- **1:1** (recommended for login): send `user_id`. Answers "is this person `user_id`?".
- **1:N**: omit `user_id`. Answers "who is this?" by searching every registered face.

---

## 3. Camera and photo

| Item | Recommendation |
|---|---|
| Camera | Front camera |
| Preview | **Mirrored** on screen (feels natural) |
| Uploaded photo / video | **Not mirrored** (raw camera image). See §4.4. |
| Resolution | 720p (1280×720) is enough; 1080p is fine |
| Photo format | JPEG, quality ~0.9 |
| Framing | Show an oval guide; the face should fill ~40–60 % of the frame width |
| Faces | Exactly **one** face in view |
| Light | Even light on the face, no strong backlight |

Every v1 `/embed` and `/verify` response (photo upload) includes a **passive liveness** result:

```json
"liveness": {
  "is_live": true, "score": 0.97, "mode": "report", "reason": null,
  "checks": {"quality": {"passed": true, "reason": null}, "anti_spoof": {"score": 0.97}}
}
```

If `reason` is set, show the hint from §6 and let the user retake the photo.

---

## 4. Active liveness scan (step by step)

The server reveals **one action at a time**. For each action the app records a short clip and
uploads it, and the response says what to do next. After the last action the app receives a
`liveness_token`.

### 4.1 Sequence

```
POST /api/v1/liveness/sessions
→ 201 {"session_id": "a1b2…", "step": 1, "total_steps": 5, "action": "smile",
       "expires_in": 180, "clip_max_sec": 5.0}

loop:
  record a clip of `action` (§4.2)
  POST /api/v1/liveness/sessions/{session_id}     multipart: file=<clip>
  → 200 {
      "step": 1, "total_steps": 5, "action": "smile",
      "passed": true, "reason": null,
      "check": {"measured": 1.24, "needed": 1.1, "passes_when": "above"},
      "attempts_left": 2,
      "next_step": 2, "next_action": "look_up",
      "completed": false, "is_live": null,
      "liveness_token": null
    }
  if completed: stop
  action = next_action          (the same action again after a failed try)

last step:
  → 200 {..., "completed": true, "is_live": true,
         "liveness_token": "Xy7…", "token_expires_in": 60}
```

Handling each response:

| Response | What the app does |
|---|---|
| `passed: true`, `completed: false` | Show ✓, then record `next_action` |
| `passed: false`, `completed: false` | Show the hint for `reason` (§6) and record **the same action** again (`attempts_left` tries remain) |
| `completed: true`, `is_live: true` | Done. Keep `liveness_token` (valid **60 s**, single use) |
| `completed: true`, `is_live: false` | Scan failed. Offer "Try again", which starts a **new** session |
| HTTP 404 | Session expired (180 s) or already finished. Start a new session. |
| HTTP 400 | The clip could not be decoded. Record and upload again (this does **not** cost an attempt). |
| HTTP 413 | Clip too large. Lower the bitrate or resolution. |

### 4.2 Recording one action

Each clip must **start with the face neutral and facing the camera**. The server uses the
first frames as the reference.

```
0.0 s – 0.7 s   prompt: "Look straight at the camera"     (reference frames)
0.7 s – 2.5 s   prompt: the action (table below)
                for turns / look up: last ~40 % "Back to center"
stop recording → upload
```

| Action | Prompt to show | Notes |
|---|---|---|
| `blink` | "Blink — close and open your eyes once" | Must be facing the camera |
| `turn_left` | "⬅ Turn your head LEFT (about 30°)" | Then back to center |
| `turn_right` | "Turn your head RIGHT (about 30°) ➡" | Then back to center |
| `smile` | "Smile — a big smile" | Facing the camera |
| `look_up` | "⬆ Look UP — tilt your head back" | Then back to center |

Clip limits: **≤ 5 s** (`clip_max_sec`) and **≤ 10 MB**. Formats: MP4 (H.264), MOV, or WebM.
About 2.5 s at 720p and ~2.5 Mbit/s is about 1 MB.

The list of actions and their count are set on the server (`LIVENESS_CHALLENGE_ACTIONS`,
`LIVENESS_CHALLENGE_COUNT`). **Don't hard-code the sequence**: always use `action` /
`next_action` from the responses.

### 4.3 Using the token (v2, same for `/api/v2/embed`)

```
POST /api/v2/verify     multipart: liveness_token=<token>, user_id=<id>     (no photo)
→ 200 {"user_id": "alice", "score": 0.82, "match": true,
       "liveness_token_verified": true, "liveness": null}
```

- The server uses the face it captured during the scan, so the app uploads **no photo**.
- It is **single use** and valid for **60 s**. Call `/api/v2/verify` or `/api/v2/embed`
  right after the scan.
- An unknown `user_id` (404) doesn't use up the token; any other answer does.

### 4.4 Mirroring — important for turn left / right

The server works out turn direction from the raw image. Uploaded clips must **not be
mirrored**. The server default is `LIVENESS_VIDEO_MIRRORED=false`.

- **Android (CameraX):** `VideoCapture` records un-mirrored by default (`MIRROR_MODE_OFF`).
  Keep it that way.
- **iOS (AVFoundation):** make sure the **recording** connection is not mirrored, while the
  preview layer can be:
  ```swift
  if let c = movieOutput.connection(with: .video), c.isVideoMirroringSupported {
      c.automaticallyAdjustsVideoMirroring = false
      c.isVideoMirrored = false
  }
  ```
- **Check:** do a `turn_left` step. It must pass when the user turns **their** left. If it only
  passes the opposite way, your clips are mirrored.

---

## 5. Code samples

The samples call your backend (your proxy), which adds `X-API-Key`: `BASE` forwards to the
face service's `/api/v1`, `BASE_V2` to `/api/v2`.

### Kotlin (OkHttp)

```kotlin
val client = OkHttpClient.Builder().callTimeout(20, TimeUnit.SECONDS).build()

fun startSession(): JSONObject =
    client.newCall(Request.Builder().url("$BASE/liveness/sessions")
        .post(ByteArray(0).toRequestBody()).build()).execute().use { JSONObject(it.body!!.string()) }

fun uploadStep(sessionId: String, clip: File): Pair<Int, JSONObject> {
    val body = MultipartBody.Builder().setType(MultipartBody.FORM)
        .addFormDataPart("file", clip.name, clip.asRequestBody("video/mp4".toMediaType()))
        .build()
    client.newCall(Request.Builder().url("$BASE/liveness/sessions/$sessionId").post(body).build())
        .execute().use { return it.code to JSONObject(it.body!!.string()) }
}

// v2: the face comes from the scan, no photo
fun verify(userId: String, token: String): Pair<Int, JSONObject> {
    val b = MultipartBody.Builder().setType(MultipartBody.FORM)
        .addFormDataPart("liveness_token", token)
        .addFormDataPart("user_id", userId)
    client.newCall(Request.Builder().url("$BASE_V2/verify").post(b.build()).build())
        .execute().use { return it.code to JSONObject(it.body!!.string()) }
}

// Scan loop
suspend fun runScan(record: suspend (action: String) -> File): String? {
    val s = startSession()
    var action = s.getString("action")
    while (true) {
        val (code, r) = uploadStep(s.getString("session_id"), record(action))
        if (code == 400) continue                      // undecodable clip: record again
        if (code != 200) return null                   // 404 expired, 413 too large, ...
        if (r.getBoolean("completed")) return if (r.optBoolean("is_live")) r.getString("liveness_token") else null
        if (!r.getBoolean("passed")) showHint(r.optString("reason"))
        action = r.getString("next_action")
    }
}
```

### Swift (URLSession)

```swift
func multipart(_ fields: [String: String], file: (name: String, data: Data, type: String)?) -> (Data, String) {
    let boundary = "Boundary-\(UUID().uuidString)"
    var body = Data()
    for (k, v) in fields {
        body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(k)\"\r\n\r\n\(v)\r\n".data(using: .utf8)!)
    }
    if let f = file {
        body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(f.name)\"\r\nContent-Type: \(f.type)\r\n\r\n".data(using: .utf8)!)
        body.append(f.data)
        body.append("\r\n".data(using: .utf8)!)
    }
    body.append("--\(boundary)--\r\n".data(using: .utf8)!)
    return (body, "multipart/form-data; boundary=\(boundary)")
}

func post(_ path: String, fields: [String: String] = [:], file: (String, Data, String)? = nil,
          base: String = BASE) async throws -> (Int, [String: Any]) {
    var req = URLRequest(url: URL(string: base + path)!)
    req.httpMethod = "POST"
    req.timeoutInterval = 20
    if fields.isEmpty && file == nil {
        req.httpBody = Data()
    } else {
        let (body, type) = multipart(fields, file: file.map { (name: $0.0, data: $0.1, type: $0.2) })
        req.httpBody = body
        req.setValue(type, forHTTPHeaderField: "Content-Type")
    }
    let (data, resp) = try await URLSession.shared.data(for: req)
    let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    return ((resp as! HTTPURLResponse).statusCode, json)
}

// Scan loop
func runScan(record: (String) async throws -> URL) async throws -> String? {
    let (_, s) = try await post("/liveness/sessions")
    let sessionId = s["session_id"] as! String
    var action = s["action"] as! String
    while true {
        let clip = try Data(contentsOf: try await record(action))
        let (code, r) = try await post("/liveness/sessions/\(sessionId)", file: ("step.mp4", clip, "video/mp4"))
        if code == 400 { continue }                       // undecodable clip: record again
        guard code == 200 else { return nil }            // 404 expired, 413 too large, ...
        if r["completed"] as? Bool == true {
            return (r["is_live"] as? Bool == true) ? r["liveness_token"] as? String : nil
        }
        if r["passed"] as? Bool == false { showHint(r["reason"] as? String) }
        action = r["next_action"] as! String
    }
}

// Verify with the token (v2, no photo)
let (code, v) = try await post("/verify",
    fields: ["user_id": userId, "liveness_token": token], base: BASE_V2)
```

---

## 6. Messages for users (`reason` → hint)

| `reason` | Show the user |
|---|---|
| `no_face` | "No face found — face the camera in good light." |
| `multiple_faces` | "Only one person in view, please." |
| `face_too_small` | "Move closer to the camera." |
| `face_out_of_frame` | "Center your face in the oval." |
| `too_blurry` | "Hold still — the photo is blurry." |
| `bad_pose` | "Look straight at the camera." |
| `spoof_detected` | "We couldn't confirm a live face. Please try again." |
| `liveness_error` | "Something went wrong. Please try again." |
| `clip_too_short` | "Keep recording a little longer." |
| `face_not_continuous` | "Keep your face in view the whole time." |
| `face_changed` | "Keep your face in view the whole time." |
| `action_not_detected` | Repeat the action prompt, with "a bit more" (e.g. "Turn a bit more") |
| `liveness_failed` (verify) | "We couldn't confirm a live face. Please try again." |

Don't tell users the exact reason for spoof detection in more detail than this. Detailed
feedback helps attackers.

---

## 7. Errors

All errors are JSON: `{"detail": "<text>", "reason": "<code, when available>"}`.

| HTTP | When | App action |
|---|---|---|
| 400 | `No face detected` (photo) or `Clip could not be decoded` (scan) | Retake |
| 401 | v2: liveness token expired or already used (`reason: token_invalid_or_expired`) | Run a new scan |
| 404 | Unknown `user_id` (1:1 verify), or liveness session expired/finished | Register first / new session |
| 413 | Clip too large | Lower bitrate/resolution |
| 422 | Only when the server runs `LIVENESS_MODE=enforce`: v1 `/embed` face not live or poor quality (see `reason`) | Show hint, retake |

---

## 8. Test checklist

- [ ] Register, then verify 1:1 with the same person → `match: true`
- [ ] Verify with another person → `match: false`
- [ ] Full scan with all actions → token → `/api/v2/verify` → `match: true`, `liveness_token_verified: true`
- [ ] Full scan → token → `/api/v2/embed` registers the face without a photo
- [ ] Reusing a token → 401
- [ ] `turn_left` passes when turning **your** left (mirroring, §4.4) — iOS and Android
- [ ] Doing nothing during a step → `action_not_detected`, retry offered
- [ ] Holding a printed photo / another phone to the camera → scan fails
- [ ] Poor light, glasses, older devices → note the `check.measured` values for tuning

A browser test page with the same flow is in `tools/face-scan-tester.html`.
