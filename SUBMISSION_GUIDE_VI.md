# Hướng Dẫn Nộp Bài Burn The Chat (Từng Click, Không Cần Biết Code)

Tất cả mã nguồn, kiểm thử (84/84 pass) và **video demo ~58 giây** đã được làm sẵn hoàn chỉnh tại:
- **Thư mục dự án:** `C:\Users\Yamal\.gemini\antigravity\scratch\openui-tui`
- **File video demo (.mp4):** `C:\Users\Yamal\.gemini\antigravity\scratch\openui-tui\demo\openui-tui-demo.mp4`

> **Mẹo quan trọng:** Hãy nộp càng sớm càng tốt trước **20/12 (11:59 PM PT)** để chắc suất **First 150 Makers ($100 OpenUI Cloud credits)** và có thêm thời gian nhận upvote cho giải **Crowd Favorite (PS5 Pro)**!

---

## Bước 1: Đưa dự án lên GitHub (công khai)

1. Mở trình duyệt, vào **https://github.com/new** (đăng nhập tài khoản GitHub của bạn).
2. Điền:
   - **Repository name:** `openui-tui`
   - Chọn **Public**
   - Không tích vào "Add a README file" (vì dự án đã có sẵn).
3. Bấm **Create repository**.
4. Trên màn hình hiện ra, copy đường link dạng `https://github.com/<ten-ban>/openui-tui.git`.
5. Mở **PowerShell** (bấm nút Windows, gõ `PowerShell`, mở lên) và dán đúng 3 dòng sau (thay `<ten-ban>` bằng tên GitHub của bạn):
   ```powershell
   cd C:\Users\Yamal\.gemini\antigravity\scratch\openui-tui
   git remote add origin https://github.com/<ten-ban>/openui-tui.git
   git push -u origin main
   ```
   *(Nếu GitHub hỏi đăng nhập, bấm Sign in trên cửa sổ hiện ra là xong!)*

---

## Bước 2: Tải video demo lên YouTube (hoặc Loom)

1. Vào **https://studio.youtube.com/** (hoặc **https://www.loom.com/**).
2. Bấm nút **Create / Tạo** -> **Upload videos / Tải video lên**.
3. Chọn file: `C:\Users\Yamal\.gemini\antigravity\scratch\openui-tui\demo\openui-tui-demo.mp4`.
4. Đặt tiêu đề: `openui-tui — Native Python OpenUI Lang 1.1 Parser & Streaming TUI Renderer (Burn The Chat)`.
5. Chọn chế độ **Public (Công khai)** hoặc **Unlisted (Không công khai)** -> Bấm **Publish / Lưu** và copy đường link video.

---

## Bước 3: Đăng bài công khai trên X (Twitter) hoặc LinkedIn

Vào **X (x.com)** hoặc **LinkedIn**, bấm tạo bài viết mới, **đính kèm trực tiếp file `openui-tui-demo.mp4`** (rất nhẹ, chỉ 4.3 MB), dán nội dung tiếng Anh dưới đây (nhớ thay link GitHub của bạn vào) rồi bấm **Post**:

```text
Built `openui-tui` for @openuidev Burn The Chat!

The official OpenUI ecosystem didn't have a native Python OpenUI Lang parser or a Terminal/TUI renderer — so I built both from scratch:

- `openui_lang`: pure-Python 1.1 parser, streaming evaluator, edit-mode patcher & reactive runtime (71/71 official conformance fixtures PASS)
- `openui_tui`: true-color Textual/Rich renderer with 62 native components, Unicode Braille charts, validated forms & zero-flicker streaming

Repo: https://github.com/<ten-ban>/openui-tui
#OpenUI #BurnTheChat #GenerativeUI #Python #TUI
```

Sau khi đăng xong, bấm vào bài viết để copy **link bài đăng** (ví dụ `https://x.com/.../status/...`).

---

## Bước 4: Nộp bài trên burnthechat.com

1. Vào **https://www.burnthechat.com/** và bấm nút **Submit Build** (đăng nhập nếu được hỏi).
2. Điền các ô trong form bằng cách copy-paste nguyên văn bên dưới:
   - **Project Name:** `openui-tui`
   - **Track:** Chọn **Renderer (Firestarter)**
   - **One-line Description:**
     `First native Python OpenUI Lang 1.1 parser & streaming true-color Terminal/TUI renderer (62 components, 71/71 official spec fixtures passing).`
   - **Repository / Package Link:** `https://github.com/<ten-ban>/openui-tui`
   - **Demo Video Link:** *(dán link YouTube/Loom ở Bước 2)*
   - **Social Post Link:** *(dán link bài đăng X/LinkedIn ở Bước 3)*
   - **Description (nếu có ô mô tả dài):**
     `openui-tui brings OpenUI Lang 1.1 natively to Python and the terminal with two cleanly separated packages: openui_lang (zero-dependency pure-Python parser, StreamingParser, @Each, ]]>openui: message protocol, merge_statements edit-mode, deterministic generate_system_prompt, and reactive Query/Mutation/Action runtime passing 59/59 parser/streaming/editing/validation fixtures + 12/12 interaction fixtures) and openui_tui (Textual + Rich true-color TUI renderer supporting 62 components, Unicode Braille charts, validated forms, split-pane studio, UNIX pipe rendering, and live LLM chat).`
3. Bấm **Submit** — Xong! Chúc bạn giật giải Mac Studio M5 Max & PS5 Pro!
