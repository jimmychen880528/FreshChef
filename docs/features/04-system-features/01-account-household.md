# 4.1 M1 帳號、家庭與通知

> 文件控制：模組 M1（帳號、家庭、通知）｜PRD 章節 §6.1（FR-M1-01 ～ FR-M1-12）、§5.2 US-M1-01 ～ 04｜來源：PRD 與程式碼（無原始功能筆記）｜基準：分支 `docs/srs-features`，程式碼與 PRD 1.0 draft（2026-12-24）｜後端領域：`identity`、`household`、`notifications`

## 4.1.1 說明與優先級

M1 讓會員用 Email 與密碼註冊、登入與管理自己的資料，在帳號內設定家庭成員、過敏、忌口與不喜歡的食材、預設用餐人數與擁有的廚具，並在查詢時取得食材的到期提醒。家庭成員是會員帳號內的設定，沒有獨立登入（PRD §3.2）。會員與管理者是分開的帳號與 session，管理者功能見 4.9。

| 優先級 | 需求 |
|---|---|
| P0 | FR-M1-01、02、03、05、07、08、09、10、11 |
| P1 | FR-M1-04 |
| P2 | FR-M1-06、12 |

| 狀態 | 需求 |
|---|---|
| 完成 | FR-M1-01、02、05、06、07、08、09、10、12 |
| 部分 | FR-M1-03（限流只存在單一 process 記憶體）、FR-M1-04（重設信無連結、SMTP 未設定回 500、未實寄驗收）、FR-M1-11（通知在 GET 時生成，無背景推播） |
| 未做 | 無 |

「完成」代表程式與自動化測試存在，不等於實機驗收（發布門檻 G03、G08 仍待實機，見 `docs/operations/release-gates.md`）。

## 4.1.2 使用情境與刺激／回應

| 編號 | 刺激 | 預期回應 | 關聯需求 |
|---|---|---|---|
| SC-M1-01 | 新使用者以未註冊的 Email 送出註冊 | 回 201 與本人資料；同一交易建立預設用餐人數 2 | FR-M1-01、09 |
| SC-M1-02 | 以已註冊 Email（含大小寫不同）再次註冊 | 回 409 `CONFLICT` | FR-M1-01 |
| SC-M1-03 | 註冊時 Email 格式錯誤、密碼少於 8 字元或顯示名稱為空 | 回 400 `VALIDATION_ERROR`，訊息「輸入資料錯誤」 | FR-M1-01 |
| SC-M1-04 | 會員以正確帳密登入 | 回 200 與 Bearer token（`expires_in` 3600） | FR-M1-02 |
| SC-M1-05 | 以不存在的 Email 或錯誤密碼登入 | 回 401 `UNAUTHORIZED`；兩種情況訊息相同 | FR-M1-02 |
| SC-M1-06 | 同一 Email 在 60 秒內嘗試登入超過 10 次 | 第 11 次起回 429 `RATE_LIMITED` | FR-M1-03 |
| SC-M1-07 | 登出後以舊 token 呼叫任一會員端點 | 回 401 | FR-M1-02 |
| SC-M1-08 | 對已註冊與未註冊的 Email 申請忘記密碼 | 兩者都回 200 與相同訊息；只有已註冊者收到信 | FR-M1-04 |
| SC-M1-09 | 伺服器未設定 SMTP 時申請忘記密碼 | 回 500 `INTERNAL_ERROR`「尚未正確設定密碼重設郵件服務」 | FR-M1-04 |
| SC-M1-10 | 使用過期、已用過或不存在的重設 token | 回 400 `VALIDATION_ERROR`「重設憑證無效或已過期」 | FR-M1-04 |
| SC-M1-11 | 重設成功後用重設前取得的 token 與舊密碼 | token 回 401；舊密碼登入回 401；新密碼登入回 200 | FR-M1-04 |
| SC-M1-12 | 會員更新顯示名稱，或送 `display_name: null` | 名稱更新回 200；null 回 400 | FR-M1-05 |
| SC-M1-13 | 上傳超過 5 MiB、非 JPEG／PNG 或動態圖片 | 分別回 413、415、415 | FR-M1-06 |
| SC-M1-14 | 會員修改密碼，目前密碼錯誤 | 回 400「目前密碼不正確」；密碼與 session 不變 | FR-M1-07 |
| SC-M1-15 | 會員修改密碼成功 | 回 200；原 token 之後回 401 | FR-M1-07 |
| SC-M1-16 | 新增家庭成員並帶過敏清單（含重複項） | 回 201；清單去重並保留首次出現順序 | FR-M1-08 |
| SC-M1-17 | 以他人成員 ID 修改或刪除 | 回 404（不洩漏存在與否） | FR-M1-08 |
| SC-M1-18 | 設定用餐人數 0、13 或字串 `"4"` | 回 400；1 與 12 可接受 | FR-M1-09 |
| SC-M1-19 | 勾選已停用或不存在的廚具 | 回 404 | FR-M1-10 |
| SC-M1-20 | 對同一廚具連續送兩次 `owned: true` | 兩次皆 200，擁有關聯只有一筆 | FR-M1-10 |
| SC-M1-21 | 開啟通知中心，庫存有已過期、今天到期與 `days` 內到期的食材 | 列出各筆提醒；重複查詢不增加筆數 | FR-M1-11 |
| SC-M1-22 | `days=2` 或 `unread_only=yes` | 回 400 | FR-M1-11 |
| SC-M1-23 | 單筆標為已讀，或「全部已讀」 | 該筆 `read=true`；全部已讀後未讀查詢為空 | FR-M1-12 |
| SC-M1-24 | 以他人通知 ID 標已讀 | 回 404 | FR-M1-12 |
| SC-M1-25 | 沒有 token、或以管理者 token 呼叫會員端點 | 沒有 token 回 401；管理者 token 回 403 | FR-M1-02、05 |

## 4.1.3 功能需求

#### FR-M1-01　Email 註冊

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-001 `POST /auth/register`（operationId `post_auth_register`） |
| 實作 | `backend/identity/router.py`（`register`）、`backend/identity/schemas.py`（`Register`）、`backend/identity/service.py`（`member_registered`）、`backend/household/api.py`（`create_default_settings`）、`frontend/src/member.ts`（UI-002） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_schemas.py`、`tests/test_api.py`（`test_invalid_registration`） |

**規格**
1. 系統應接受 `email`、`password`、`display_name` 註冊會員，成功時回 201 與 `{id, email, display_name, avatar_url}`。
2. 系統應將 Email 前後空白去除並轉為小寫後儲存，格式須符合 `[^\s@]+@[^\s@]+\.[^\s@]+` 且長度 1～254。
3. 系統應要求 `password` 為 8～128 字元的字串、`display_name` 為去除前後空白後 1～100 字元的字串；非字串型別（例如數字）不得被自動轉型。
4. 系統應在 Email 已被註冊時回 409 `CONFLICT`，訊息「Email 已被註冊」；Email 比對不分大小寫。
5. 系統應在同一交易中為新會員建立預設家庭設定（用餐人數 2）。
6. 系統不得在回應中包含密碼或密碼雜湊；密碼只能以雜湊儲存。
7. 系統應對驗證失敗回 400 `VALIDATION_ERROR`，回應本文為 `{"success":false,"error":{"code":"VALIDATION_ERROR","message":"輸入資料錯誤"}}`，不回傳原始密碼。

**驗收準則**
- Given 未註冊的 Email；When 送出註冊；Then 回 201，`data.email` 為小寫，`data` 不含 `password_hash`。
- Given 已註冊的 Email；When 再送出同一份註冊資料；Then 回 409，`error.code` 為 `CONFLICT`。
- Given `email: "bad"`、`password: "p"`、`display_name: "x"`；When 註冊；Then 回 400 且本文與規格 7 完全相同。
- Given `email: " DEMO@EXAMPLE.COM "`；When 驗證輸入；Then 正規化為 `demo@example.com`。
- Given 註冊成功；When 以該會員 `GET /family/settings`；Then 回 `{"servings":2}`。

**備註**：註冊請求的 `extra` 欄位被忽略（`extra="ignore"`），與家庭端點的 `extra="forbid"` 不同。

#### FR-M1-02　登入、session 與登出

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-002 `POST /auth/login`（`post_auth_login`）、API-003 `POST /auth/logout`（`post_auth_logout`） |
| 實作 | `backend/identity/router.py`（`login`、`logout`、`check_hash`）、`backend/identity/service.py`（`issue`、`authorized`）、`backend/kernel/security.py`（`require`、`key`、`TTL`）、`backend/identity/models.py`（`UserSession`）、`frontend/src/member.ts`（UI-001）、`frontend/src/api.ts` |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_e2e_support.py`、`tests/test_api.py`（`test_no_token`）、`tests/test_observability.py`（角色與 session 檢查）、`e2e/browser_workflow.py` |

**規格**
1. 系統應在 Email 與密碼正確時回 200 與 `{access_token, token_type: "Bearer", expires_in: 3600}`。
2. 系統應以 HS256 簽發 JWT，含 `sub`、`role`、`jti`、`iat`、`exp`、`iss=freshchef-api`、`aud=freshchef-user`。
3. 系統應在簽發時於資料庫保存 token 的 SHA-256 雜湊與到期時間（`user_sessions`），並更新會員 `last_login`。
4. 系統應在 Email 不存在與密碼錯誤兩種情況回相同的 401 `UNAUTHORIZED`，且不得因此洩漏帳號是否存在。
5. 系統應在每次呼叫受保護端點時驗證簽章、`iss`、`aud`、`exp`，並確認資料庫 session 未撤銷且未過期；任一不符回 401。
6. 系統應在登出時只撤銷該次請求所用 token 對應的 session 並回 200；撤銷後同一 token 回 401。
7. 系統應對缺少 `Authorization: Bearer`、token 超過 4096 字元或格式無效的請求回 401。
8. 系統應對角色不符的 token（管理者 token 呼叫會員端點）回 403 `FORBIDDEN`。
9. 系統應在未設定 32 位元組以上的 `JWT_SECRET_KEY` 時回 500 `INTERNAL_ERROR`，不得簽發 token。

**驗收準則**
- Given 已註冊會員；When `POST /auth/login` 帶正確帳密；Then 回 200，`data.token_type` 為 `Bearer`，`data.expires_in` 為 3600。
- Given 不存在的 Email；When 登入；Then 回 401，`error.code` 為 `UNAUTHORIZED`，與密碼錯誤時的回應相同。
- Given 已登入會員；When `POST /auth/logout` 後以同一 token `GET /users/me`；Then 回 401。
- Given 會員同時持有兩個 token；When 只登出其中一個；Then 另一個 token 仍可呼叫 `GET /users/me`（依程式：只撤銷當次 session；無專屬測試）。
- Given 管理者 token；When `GET /users/me`；Then 回 403。
- Given 沒有 `Authorization`；When 呼叫 `GET /users/me`；Then 回 401，`error.code` 為 `UNAUTHORIZED`。

#### FR-M1-03　登入與忘記密碼限流

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 部分：Limiter 存在 process 記憶體，多 worker／多副本失效 |
| PRD | §6.1 |
| 介面 | 無（內部機制，套用於 API-002、API-004，管理者登入 API-045 另見 FR-AD-01） |
| 實作 | `backend/kernel/ratelimit.py`（`Limiter`、`rate`）、`backend/identity/router.py`（`login`、`forgot_password`）、`backend/main.py`（`app.state.limiter`） |
| 驗證 | 無自動化測試（`tests/test_live_price_guard.py` 僅測同一個 `Limiter` 類別在比價的用法） |

**規格**
1. 系統應對 `POST /auth/login` 以「來源 IP」與「Email（不分大小寫）」兩個計數桶限流，視窗為滑動 60 秒；Email 桶上限 10 次，IP 桶上限 50 次。
2. 系統應對 `POST /auth/forgot-password` 以同一機制限流，Email 桶上限 5 次，IP 桶上限 25 次。
3. 系統應在任一計數桶超限時回 429 `RATE_LIMITED`，訊息「嘗試次數過多，請稍後再試」。
4. 系統應在驗證憑證之前計次，成功與失敗的嘗試都計入。
5. 系統應在請求內容驗證失敗（400）時不計次，因為限流在輸入驗證之後執行。
6. 系統應限制計數桶總數為 10000 個，超過時淘汰最久未使用者。
7. 系統可在多 worker 或多副本部署時各自計數（已知限制，見 4.1.7）。

**驗收準則**
- Given 同一 Email 在 60 秒內已嘗試登入 10 次；When 第 11 次登入；Then 回 429，`error.code` 為 `RATE_LIMITED`（依程式推導，無自動化測試）。
- Given 同一 Email 的 5 次忘記密碼申請；When 第 6 次申請；Then 回 429（依程式推導，無自動化測試）。
- Given 60 秒視窗已過；When 再登入；Then 不因先前嘗試被拒（依程式推導）。

**備註**：IP 取自 `request.client.host`；經反向代理時是否為真實來源 IP 取決於部署（K05 列為「反代信任」待評估）。PRD 附錄 B 標「無專屬測試」，與本檔一致。

#### FR-M1-04　忘記密碼與重設密碼

| 屬性 | 內容 |
|---|---|
| 優先級 | P1 |
| 狀態 | 部分：信件只含 token 無重設連結；SMTP 未設定時一律回 500；未實寄驗收（G08） |
| PRD | §6.1 |
| 介面 | API-004 `POST /auth/forgot-password`（`post_auth_forgot_password`）、API-005 `POST /auth/reset-password`（`post_auth_reset_password`） |
| 實作 | `backend/identity/router.py`（`forgot_password`、`reset_password`、`revoke_all`）、`backend/integrations/mail/smtp.py`（`smtp_config`、`send_reset`）、`backend/identity/models.py`（`PasswordReset`）、`frontend/src/member.ts`（`forgot`、`reset` 頁） |
| 驗證 | `tests/test_pg_service_sources.py`（`test_password_reset_mock_delivery`）、`tests/test_service_integrations.py`（SMTP 傳輸替身）、`tests/test_pg_workflow.py`（SMTP 未設定的環境準備） |

**規格**
1. 系統應對任何通過格式驗證與限流的忘記密碼請求回 200 與固定訊息「若信箱已註冊，將收到重設密碼通知」，不論 Email 是否已註冊。
2. 系統應在 Email 已註冊時產生一次性 token，只在資料庫保存其 SHA-256 雜湊，效期 15 分鐘，並撤銷該會員先前尚未撤銷的重設憑證。
3. 系統應在 Email 已註冊時以 SMTP 寄出含 token 的信件（主旨「FreshChef 密碼重設」，內容為 token 本身，不含重設連結）。
4. 系統應在 SMTP 寄送失敗時只記錄通用錯誤訊息，不得在日誌或回應中輸出 token 或供應商錯誤原文，且仍回 200。
5. 系統應在 SMTP 設定缺失或不合法時回 500 `INTERNAL_ERROR`「尚未正確設定密碼重設郵件服務」；此檢查發生在查詢帳號之前，因此與帳號是否存在無關。
6. 系統應在 `POST /auth/reset-password` 接受 `reset_token`（1～512 字元）與 `new_password`（8～128 字元），憑證有效時更新密碼並回 200。
7. 系統應在重設成功時撤銷該會員所有 `user_sessions` 與所有重設憑證。
8. 系統應在憑證不存在、已用過、已撤銷或已過期時回 400 `VALIDATION_ERROR`「重設憑證無效或已過期」。
9. 系統應使用 `SMTP_SECURITY` 為 `starttls` 或 `ssl` 的加密連線，TLS 失敗時不得降級為明文，連線逾時 10 秒。

**驗收準則**
- Given 已註冊與未註冊兩個 Email；When 各自申請忘記密碼；Then 兩個回應本文相同，且寄信函式只被呼叫一次（收件者為已註冊者）。
- Given 取得有效重設 token；When `POST /auth/reset-password` 帶新密碼；Then 回 200，且以該 token 再重設一次回 400。
- Given 重設前取得的登入 token；When 重設成功後 `GET /users/me`；Then 回 401。
- Given 重設成功；When 以舊密碼登入；Then 回 401；以新密碼登入回 200。
- Given `SMTP_HOST` 為空；When 申請忘記密碼；Then 回 500 `INTERNAL_ERROR`（依程式與 `tests/test_service_integrations.py` 的設定檢查；端點層無專屬測試）。
- Given `SMTP_SECURITY=starttls` 且 STARTTLS 失敗；When 寄信；Then 不呼叫 `login` 與 `send_message`（`test_smtp_no_fallback_after_tls_fail`）。

**備註**：PRD Q9 提議信件改附連結、SMTP 檢查移到啟動時，尚未實作。寄信在請求路徑上同步執行。

#### FR-M1-05　個人資料讀取與更新

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-006 `GET /users/me`（`get_users_me`）、API-007 `PATCH /users/me`（`patch_users_me`） |
| 實作 | `backend/identity/router.py`（`me`、`update_me`）、`backend/identity/schemas.py`（`UserUpdate`）、`frontend/src/member.ts`（UI-020 `profile`） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_schemas.py`、`tests/test_api.py`（`test_no_token`） |

**規格**
1. 系統應在 `GET /users/me` 回傳本人的 `{id, email, display_name, avatar_url}`，身分以 token 為準，不接受前端傳入的使用者 ID。
2. 系統應在 `PATCH /users/me` 只更新有提供的 `display_name`（去除前後空白後 1～100 字元）。
3. 系統不得接受 `display_name: null` 或非字串值，應回 400。
4. 系統應在沒有提供任何欄位時回 200 與未變動的資料。
5. 系統不得透過此端點變更 Email；未知欄位被忽略。

**驗收準則**
- Given 已登入會員；When `PATCH /users/me` 帶 `{"display_name":"新暱稱"}`；Then 回 200，之後 `GET /users/me` 的 `display_name` 為「新暱稱」。
- Given `display_name` 為 `null` 或 `123`；When 更新；Then 驗證失敗（400）。
- Given 空的 PATCH 本文；When 更新；Then `model_fields_set` 為空，名稱不變。

#### FR-M1-06　上傳頭像

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成；頭像 URL 公開、舊檔不清理（K06） |
| PRD | §6.1 |
| 介面 | API-008 `POST /users/me/avatar`（`post_users_me_avatar`）；讀取檔案 `GET /media/avatars/{filename}`（不在 OpenAPI） |
| 實作 | `backend/identity/avatar.py`（`upload`、`encode_image`、`media`、`image_url`）、`frontend/src/member.ts`（`avatarMarkup`、`avatar-form`） |
| 驗證 | `tests/test_api.py`（只測未帶 token 回 401）、`tests/test_http_safety.py`（`/media/avatars/*` 的安全標頭）、`tests/test_backup_restore.py`（頭像檔名與備份）；上傳與重新編碼本身無自動化測試 |

**規格**
1. 系統應接受 multipart 欄位 `file`，內容須為單幀 JPEG 或 PNG。
2. 系統應拒絕超過 5 MiB 的檔案（413 `FILE_TOO_LARGE`）、空檔案（400）、像素總數超過 20,000,000 或疑似解壓縮炸彈（413）、非 JPEG／PNG 或動態圖片（415 `UNSUPPORTED_MEDIA_TYPE`）、無法解析的影像（415）。
3. 系統應依 EXIF 方向校正後轉為 RGB，縮放至長邊最多 512 像素，重新編碼為品質 90 的 JPEG，不保留原檔的 metadata。
4. 系統應以 48 個隨機十六進位字元加 `.jpg` 為檔名，不使用上傳者提供的檔名。
5. 系統應更新會員的 `avatar_url` 為 `AVATAR_PUBLIC_BASE_URL`（預設 `http://127.0.0.1:8000`）加 `/media/avatars/<檔名>`，並回 200 與本人資料。
6. 系統應在 `AVATAR_PUBLIC_BASE_URL` 不合法（非 https，或 http 但主機不是 localhost、127.0.0.1、::1，或含帳密、路徑、query、fragment）時回 500 `INTERNAL_ERROR`。
7. 系統應只在檔名符合規則且 `users.avatar_url` 有對應紀錄時由 `GET /media/avatars/{filename}` 回傳檔案，否則回 404 `NOT_FOUND`；回應帶 `Cache-Control: no-store` 與 `X-Content-Type-Options: nosniff`。
8. 系統不得跟隨符號連結或 Windows reparse point 讀取頭像檔。

**驗收準則**
- Given 6 MiB 的 JPEG；When 上傳；Then 回 413 `FILE_TOO_LARGE`（依程式，無自動化測試）。
- Given GIF 檔；When 上傳；Then 回 415（依程式，無自動化測試）。
- Given 成功上傳；When 讀取回傳的 `avatar_url` 路徑；Then 回 200、`Content-Type: image/jpeg`。
- Given 檔名不是 48 位十六進位加 `.jpg`；When `GET /media/avatars/{filename}`；Then 回 404。
- Given 沒有 token；When `POST /users/me/avatar`；Then 回 401（`test_no_token`）。

**備註**：PRD 附錄 B 將 FR-M1-06 對應到 `tests/test_api.py`，但該檔只驗證未登入回 401，並未覆蓋上傳與影像處理。舊頭像檔在更新後不會被刪除（K06）。檔案先寫入磁碟再提交資料庫。

#### FR-M1-07　修改密碼

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-009 `PATCH /users/me/password`（`patch_users_me_password`） |
| 實作 | `backend/identity/router.py`（`change_password`、`revoke_all`）、`backend/identity/schemas.py`（`ChangePassword`）、`frontend/src/member.ts`（`password-form`） |
| 驗證 | `tests/test_pg_workflow.py`、`tests/test_schemas.py` |

**規格**
1. 系統應接受 `current_password` 與 `new_password`，兩者皆為 8～128 字元的字串。
2. 系統應在目前密碼不正確時回 400 `VALIDATION_ERROR`「目前密碼不正確」，且不變更密碼或 session。
3. 系統應在成功時更新密碼雜湊並撤銷該會員所有 `user_sessions` 與重設憑證（含發出請求的這個 session），回 200 與訊息「密碼修改成功，請重新登入」。
4. 系統應在撤銷後讓所有舊 token 回 401。

**驗收準則**
- Given 已登入的兩個 session；When 修改密碼成功；Then 兩個舊 token 之後的請求都回 401（US-M1-02）。
- Given `current_password` 錯誤；When 修改；Then 回 400，原密碼仍可登入。
- Given 修改成功；When 以新密碼登入；Then 回 200（依程式；`test_pg_workflow` 驗證修改後舊 token 回 401）。

#### FR-M1-08　家庭成員與飲食限制

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-026 `GET /family/members`（`get_family_members`）、API-027 `POST /family/members`（`post_family_members`）、API-028 `PATCH /family/members/{id}`（`patch_family_members_id`）、API-029 `DELETE /family/members/{id}`（`delete_family_members_id`） |
| 實作 | `backend/household/router.py`、`backend/household/schemas.py`（`MemberCreate`、`MemberPatch`、`KINDS`）、`backend/household/models.py`（`FamilyMember`、`MemberFoodRestriction`）、`backend/household/api.py`（`restrictions_for`，供推薦使用）、`frontend/src/household.ts`（UI-019） |
| 驗證 | `tests/test_pg_household.py`、`tests/test_household_schemas.py`、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py`（E2E-05） |

**規格**
1. 系統應在 `GET /family/members` 回傳本人所有成員，每筆含 `id`、`name`、`notes`（無備註為空字串）、`allergens`、`avoid_foods`、`dislikes`（皆為字串陣列，預設空陣列）。
2. 系統應在 `POST /family/members` 要求 `name`（去除空白後 1～100 字元），可選 `notes` 與三個清單，成功回 201 與新成員。
3. 系統應在 `PATCH /family/members/{id}` 只修改有提供的欄位；提供空陣列時應清空該清單；本文為空或任一已提供欄位為 `null` 時回 400。
4. 系統應在 `DELETE /family/members/{id}` 刪除成員與其所有飲食限制並回 200；刪除後該成員不再出現於清單。
5. 系統應將清單內各名稱限制為 1～100 字元且不含 NUL，並去除重複項、保留首次出現順序。
6. 系統應將 `notes` 限制在 65535 位元組以內。
7. 系統應對本文中的未知欄位（例如 `user_id`）回 400，因此不得讓前端指定資料擁有者。
8. 系統應對不存在或屬於他人的成員 ID 回 404 `NOT_FOUND`，不得區分兩者。
9. 系統應將三種限制以 `allergen`、`avoid`、`dislike` 儲存，供推薦與菜單讀取（過敏展開規則見 4.4）。

**驗收準則**
- Given 成員 A 設過敏 `["牛奶","牛奶","花生"]`；When 建立；Then 回 201，`allergens` 為 `["牛奶","花生"]`。
- Given 另一位會員 V；When 對 A 的成員 ID 做 PATCH 或 DELETE；Then 皆回 404，且 V 的 `GET /family/members` 為空陣列。
- Given 成員存在；When `PATCH` 帶 `{}` 或 `{"allergens":null}`；Then 回 400。
- Given `PATCH` 帶 `{"allergens":[]}`；When 完成；Then 該成員 `allergens` 為空且其他欄位不變。
- Given 刪除成員；When 查 `member_food_restrictions`；Then 該成員的列數為 0。
- Given `notes` 為 30000 個中文字（超過 65535 位元組）；When 建立；Then 驗證失敗。
- Given 家庭成員 A 設過敏「蝦」；When 產生今日推薦；Then 結果不含任何含蝦或其衍生詞的食譜（US-M1-03；此項屬 M4 驗收，見 4.4）。

#### FR-M1-09　家庭預設用餐人數

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-034 `GET /family/settings`（`get_family_settings`）、API-035 `PUT /family/settings`（`put_family_settings`） |
| 實作 | `backend/household/router.py`（`get_settings`、`put_settings`）、`backend/household/schemas.py`（`FamilySettingsInput`）、`backend/household/models.py`（`FamilySettings`）、`frontend/src/household.ts`（`servingsPayload`） |
| 驗證 | `tests/test_pg_household.py`、`tests/test_household_schemas.py`、`e2e/browser_workflow.py` |

**規格**
1. 系統應在 `GET /family/settings` 回傳 `{"servings": n}`；會員尚無設定列時回 2。
2. 系統應在 `PUT /family/settings` 只接受型別為整數且介於 1～12 的 `servings`，成功回 200 與 `{"servings": n}`。
3. 系統應對 0、13、小數、字串（如 `"4"`）、布林值與 `null` 回 400。
4. 系統應讓各會員的設定彼此獨立。

**驗收準則**
- Given 新註冊會員；When `GET /family/settings`；Then 回 `{"servings":2}`。
- Given `servings` 為 1 與 12；When `PUT`；Then 皆回 200 並回傳同值。
- Given `servings` 為 0、13、`"4"`；When `PUT`；Then 皆回 400，設定維持 12。
- Given 會員 U 設為 12；When 會員 V `GET`；Then V 仍為 2。

#### FR-M1-10　廚具清單與擁有

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-022 `GET /kitchenware`（`operation_API_022`）、API-054 `PUT /kitchenware/{id}/ownership`（`operation_API_054`） |
| 實作 | `backend/household/kitchenware.py`（`tools`、`ownership`、`find`）、`backend/household/models.py`（`Kitchenware`、`UserKitchenware`）、`backend/household/api.py`（`owned_tool_names`、`active_tools`）、`frontend/src/member.ts`（UI-007 `toolsPage`） |
| 驗證 | `tests/test_pg_inventory.py`（`test_inventory_workflow`）、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py`（E2E-05） |

**規格**
1. 系統應在 `GET /kitchenware` 只列出啟用中的廚具，每筆含 `id`、`name`、`owned`（該會員是否擁有），依 `id` 排序。
2. 系統應支援選填查詢參數 `q`（最多 40 字元、不分大小寫的子字串比對）與 `owned`（只接受 `true`、`false`）。
3. 系統應在 `PUT /kitchenware/{id}/ownership` 接受 `{"owned": <bool>}`，只異動本人的擁有關聯，成功回 200 與 `{id, name, owned}`。
4. 系統應讓重送相同的 `owned` 值產生相同結果（冪等），不得出現重複關聯或錯誤。
5. 系統不得提供會員建立或修改廚具主檔的能力；主檔只由管理者維護（見 FR-AD-05）。
6. 系統應對停用或不存在的廚具 ID 回 404 `NOT_FOUND`。
7. 系統應在管理者停用廚具時保留會員既有的擁有關聯，重新啟用後 `GET /kitchenware?owned=true` 再度列出該廚具。

**驗收準則**
- Given 啟用中的廚具；When 連續兩次 `PUT ... {"owned":true}`；Then 皆回 200，`GET /kitchenware?owned=true` 列出該廚具一次。
- Given 會員 V 未勾選；When V `GET /kitchenware?owned=true`；Then 不含該廚具。
- Given 管理者已停用該廚具；When 會員 `PUT .../ownership`；Then 回 404。
- Given 管理者重新啟用該廚具；When 先前已勾選的會員 `GET /kitchenware?owned=true`；Then 該廚具再度出現。
- Given `owned=maybe`；When `GET /kitchenware`；Then 回 400。

**備註**：PRD 的「證據」欄指向 `backend/food_knowledge/interface/admin_router.py`，實際會員廚具與廚具主檔路由在 `backend/household/kitchenware.py`（`admin_router.py` 只有食材分類）。

#### FR-M1-11　到期提醒清單

| 屬性 | 內容 |
|---|---|
| 優先級 | P0 |
| 狀態 | 部分：通知在 GET 時才寫入生成，無背景排程或推播 |
| PRD | §6.1 |
| 介面 | API-042 `GET /notifications`（`get_notifications`） |
| 實作 | `backend/notifications/router.py`（`list_notifications`）、`backend/notifications/rules.py`（`notification_type`、`notification_message`）、`backend/notifications/models.py`、`backend/inventory/api.py`（`expiring_batches`）、`backend/kernel/deps.py`（`days_value`、`bool_query`）、`frontend/src/notifications.ts`（UI-018） |
| 驗證 | `tests/test_pg_household.py`（`test_family_and_notifications`）、`tests/test_household_schemas.py`（日期邊界與訊息）、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py` |

**規格**
1. 系統應在 `GET /notifications` 依本人庫存計算並回傳提醒清單，每筆含 `id`、`ingredient_id`、`type`、`message`、`read`、`created_at`。
2. 系統應接受查詢參數 `days`（只允許 1、3、5，預設 3）與 `unread_only`（只允許 `true`、`false`，預設 `false`），其他值回 400。
3. 系統應只為「有剩餘、未刪除且有效期」的食材產生提醒：效期早於今天為 `expired`，效期在今天到今天加 `days` 天（含）之間為 `expiring`。
4. 系統應以台灣時區的今天計算日期。
5. 系統應將提醒訊息格式化為「<名稱> 已過期（效期 YYYY-MM-DD）」或「<名稱> 即將到期（效期 YYYY-MM-DD）」。
6. 系統應在同一會員、食材、類別與效期組合上只保留一筆通知，重複查詢不增加筆數，也不覆蓋已讀狀態。
7. 系統應只顯示目前日期、狀態與範圍仍有效的通知，並依效期、通知 ID 排序；已用完、已刪除、效期改變後的舊通知保留在資料庫但不顯示。
8. 系統不得顯示其他會員的通知。
9. 系統應在效期改變後為新日期產生新通知（未讀）。

**驗收準則**
- Given 庫存有效期為昨天、今天、明天的三筆食材；When `GET /notifications?days=3`；Then 回三筆，昨天者 `type=expired`，今天者 `type=expiring`，皆 `read=false`。
- Given 效期為今天加 4 天與加 6 天的食材；When `days=5`；Then 只包含加 4 天者。
- Given 已用完或已刪除的食材；When 查詢；Then 不產生通知。
- Given 重複查詢；When 比較兩次回應；Then 內容相同。
- Given 另一位會員有自己的即期食材；When 該會員查詢；Then 只看到自己的通知。
- Given 把今天到期的食材效期改為加 3 天；When 再查詢；Then 該食材通知為新 `id` 且 `read=false`，資料庫中該食材共有 2 筆通知。
- Given `days=2`；When 查詢；Then 回 400。
- Given 一筆 2 天內到期且有剩餘的食材；When 開啟效期通知中心（UI-018）；Then 看到該筆提醒（US-M1-04）。

**備註**：通知只在查詢時生成，沒有背景排程、App 推播或 Email 提醒（PRD §3.2；K13）。缺效期資料的食材不產生通知。

#### FR-M1-12　通知已讀

| 屬性 | 內容 |
|---|---|
| 優先級 | P2 |
| 狀態 | 完成 |
| PRD | §6.1 |
| 介面 | API-043 `PATCH /notifications/{id}`（`patch_notifications_id`）、API-044 `POST /notifications/read-all`（`post_notifications_read_all`） |
| 實作 | `backend/notifications/router.py`（`mark_read`、`read_all`）、`backend/notifications/schemas.py`（`NotificationUpdate`）、`frontend/src/notifications.ts` |
| 驗證 | `tests/test_pg_household.py`、`tests/test_household_schemas.py`（`test_read_boolean`）、`tests/test_api.py`（`test_no_token`）、`e2e/browser_workflow.py` |

**規格**
1. 系統應在 `PATCH /notifications/{id}` 接受 `{"read": <bool>}`（型別須為布林），更新本人通知並回 200 與該筆通知。
2. 系統應對非布林值（如 `"true"`、`1`、`null`）回 400。
3. 系統應對不存在或屬於他人的通知 ID 回 404 `NOT_FOUND`。
4. 系統應在 `POST /notifications/read-all` 將本人所有未讀通知（含目前未顯示的歷史通知）標為已讀並回 200。
5. 系統不得變更其他會員的通知。

**驗收準則**
- Given 一筆未讀通知；When `PATCH` 帶 `{"read":true}`；Then 回 200，`read=true`，且 `unread_only=true` 的查詢不再含它。
- Given 三筆未讀通知；When `POST /notifications/read-all`；Then `unread_only=true` 且 `days=5` 的查詢為空（US-M1-04：未讀數為 0）。
- Given 會員 V 對 U 的通知 ID 做 `PATCH`；When 送出；Then 回 404。
- Given `{"read":"true"}`；When `PATCH`；Then 回 400。
- Given `read-all` 由 U 執行；When V 查詢；Then V 的通知仍為未讀。

**備註**：`PATCH` 也可把 `read` 設回 `false`（測試 `test_family_and_notifications` 驗證），PRD 只寫「單筆已讀」。

## 4.1.4 業務規則與資料需求

| 編號 | 規則 | 關聯需求 | 來源 |
|---|---|---|---|
| BR-M1-01 | Email 去除空白、轉小寫，格式 `[^\s@]+@[^\s@]+\.[^\s@]+`，長度 1～254；資料庫以 CITEXT 唯一，因此重複判斷不分大小寫 | FR-M1-01、02、04 | `backend/identity/schemas.py`、`database/001_schema.sql` |
| BR-M1-02 | 密碼 8～128 字元的嚴格字串；以 Werkzeug 雜湊儲存 | FR-M1-01、04、07 | `backend/identity/schemas.py`、`backend/identity/router.py` |
| BR-M1-03 | JWT 為 HS256，`expires_in` 3600 秒，`iss=freshchef-api`，`aud=freshchef-user`；資料庫另存 token 的 SHA-256 與到期、撤銷時間；`JWT_SECRET_KEY` 至少 32 位元組 | FR-M1-02 | `backend/kernel/security.py`、`backend/identity/service.py` |
| BR-M1-04 | 登入失敗不區分「無此帳號」與「密碼錯誤」（無此帳號時仍比對一個隨機雜湊） | FR-M1-02 | `backend/identity/router.py`（`DUMMY_HASH`、`check_hash`） |
| BR-M1-05 | 限流為滑動 60 秒視窗：Email 桶（登入 10、忘記密碼 5）與 IP 桶（Email 桶的 5 倍）；計數桶總數上限 10000 | FR-M1-03 | `backend/kernel/ratelimit.py` |
| BR-M1-06 | 重設憑證效期 15 分鐘、一次性，只存雜湊；新申請會撤銷舊的未用憑證 | FR-M1-04 | `backend/identity/router.py` |
| BR-M1-07 | 改密碼與重設密碼都撤銷該會員全部 session 與重設憑證 | FR-M1-04、07 | `backend/identity/router.py`（`revoke_all`） |
| BR-M1-08 | 頭像：JPEG／PNG 單幀、檔案 ≤ 5 MiB、像素 ≤ 20,000,000、長邊縮至 512、重新編碼 JPEG 品質 90、48 位十六進位隨機檔名 | FR-M1-06 | `backend/identity/avatar.py` |
| BR-M1-09 | 家庭資料以 token 中的使用者 ID 隔離；他人資源一律 404；限制名稱去重並保序；成員唯一鍵為 `(member_id, kind, name)` | FR-M1-08 | `backend/household/router.py`、`database/001_schema.sql` |
| BR-M1-10 | 用餐人數為 1～12 的整數，預設 2（資料庫 `CHECK (servings BETWEEN 1 AND 12)`） | FR-M1-09 | `backend/household/schemas.py`、`database/001_schema.sql` |
| BR-M1-11 | 廚具擁有關聯以 `(user_id, kitchenware_id)` 為主鍵；寫入使用 `ON CONFLICT DO NOTHING`；停用廚具不刪除關聯 | FR-M1-10 | `backend/household/kitchenware.py` |
| BR-M1-12 | 通知唯一鍵 `(user_id, ingredient_id, type, expiry_date)`，`type` 只有 `expiring`、`expired`；`(user_id, ingredient_id)` 外鍵到 `ingredients` | FR-M1-11、12 | `database/001_schema.sql`、`backend/notifications/router.py` |
| BR-M1-13 | 通知判定：僅 `stock_status=remaining`、未刪除、有效期者；今天以台灣時區計 | FR-M1-11 | `backend/notifications/rules.py`、`backend/kernel/clock.py` |

**資料表（皆定義於 Alembic 基線 `0001`，內容為 `database/001_schema.sql`；M1 沒有專屬的後續 migration，`0002` ～ `0013` 不新增或修改 M1 資料表）**

| 資料表 | 用途 | 讀寫 |
|---|---|---|
| `users` | 會員（`email` CITEXT 唯一、`password_hash`、`display_name`、`avatar_url`、`last_login`） | FR-M1-01、02、05、06、07 寫；04 讀寫 |
| `user_sessions` | 會員 session（`token_hash` 唯一、`expires_at`、`revoked_at`） | FR-M1-02、04、07 |
| `password_resets` | 重設憑證（結構同 session） | FR-M1-04、07 |
| `family_settings` | 每會員一列的用餐人數 | FR-M1-01（建立）、09 |
| `family_members` | 家庭成員（`name`、`notes`），`UNIQUE (user_id, id)` | FR-M1-08 |
| `member_food_restrictions` | 成員的過敏、忌口、不喜歡（`kind`、`name`） | FR-M1-08 |
| `kitchenware_catalog` | 廚具主檔（`active`），由 `database/seed.sql` 預置炒鍋、電鍋、氣炸鍋、烤箱、微波爐、平底鍋、湯鍋 | FR-M1-10 讀 |
| `user_kitchenware` | 會員擁有的廚具 | FR-M1-10 |
| `notifications` | 站內到期通知 | FR-M1-11、12 |
| `ingredients` | 庫存批次（由 M3 維護） | FR-M1-11 讀 |

## 4.1.5 介面需求

**使用者介面**（前端 hash 路由，標題取自 `frontend/src/member.ts` 的 `titles`）

| UI | 頁面 | 對應需求 | 實作 |
|---|---|---|---|
| UI-001 `#1` | 登入（含「忘記密碼」連結） | FR-M1-02、03 | `frontend/src/member.ts`（`authPage`） |
| UI-002 `#2` | 會員註冊 | FR-M1-01 | 同上 |
| `#forgot`、`#reset` | 忘記密碼、重設密碼 | FR-M1-04 | 同上 |
| UI-020 `#20` | 個人資料設定：改名、上傳頭像、改密碼、登出 | FR-M1-05、06、07、02 | `frontend/src/member.ts`（`profile`） |
| UI-019 `#19` | 家庭設定與成員 | FR-M1-08、09 | `frontend/src/household.ts` |
| UI-007 `#7` | 我的廚具 | FR-M1-10 | `frontend/src/member.ts`（`toolsPage`） |
| UI-018 `#18` | 站內效期提醒（頁面註明「載入時依現有庫存產生…不是背景推播」） | FR-M1-11、12 | `frontend/src/notifications.ts` |

前端以 `sessionStorage` 存放 token，收到 401 或 403 時清除並回到登入頁（`frontend/src/api.ts`）。

**軟體介面**（路徑省略 `/api/v1`；成功信封 `{"success":true,"data":...}`，失敗信封 `{"success":false,"error":{"code","message"}}`）

| API | 方法與路徑 | operationId | 成功 | 已實作的錯誤 |
|---|---|---|---|---|
| API-001 | `POST /auth/register` | `post_auth_register` | 201 | 400、409 `CONFLICT`、500 |
| API-002 | `POST /auth/login` | `post_auth_login` | 200 | 400、401 `UNAUTHORIZED`、429 `RATE_LIMITED`、500 |
| API-003 | `POST /auth/logout` | `post_auth_logout` | 200 | 401、403、500 |
| API-004 | `POST /auth/forgot-password` | `post_auth_forgot_password` | 200 | 400、429、500（SMTP 設定） |
| API-005 | `POST /auth/reset-password` | `post_auth_reset_password` | 200 | 400 |
| API-006 | `GET /users/me` | `get_users_me` | 200 | 401、403 |
| API-007 | `PATCH /users/me` | `patch_users_me` | 200 | 400、401、403 |
| API-008 | `POST /users/me/avatar` | `post_users_me_avatar` | 200 | 400、401、403、413、415、500 |
| API-009 | `PATCH /users/me/password` | `patch_users_me_password` | 200 | 400、401、403 |
| API-022 | `GET /kitchenware` | `operation_API_022` | 200 | 400、401、403 |
| API-054 | `PUT /kitchenware/{id}/ownership` | `operation_API_054` | 200 | 400、401、403、404 |
| API-026 | `GET /family/members` | `get_family_members` | 200 | 401、403 |
| API-027 | `POST /family/members` | `post_family_members` | 201 | 400、401、403 |
| API-028 | `PATCH /family/members/{id}` | `patch_family_members_id` | 200 | 400、401、403、404 |
| API-029 | `DELETE /family/members/{id}` | `delete_family_members_id` | 200 | 401、403、404 |
| API-034 | `GET /family/settings` | `get_family_settings` | 200 | 401、403 |
| API-035 | `PUT /family/settings` | `put_family_settings` | 200 | 400、401、403 |
| API-042 | `GET /notifications` | `get_notifications` | 200 | 400、401、403 |
| API-043 | `PATCH /notifications/{id}` | `patch_notifications_id` | 200 | 400、401、403、404 |
| API-044 | `POST /notifications/read-all` | `post_notifications_read_all` | 200 | 401、403 |
| （非契約） | `GET /media/avatars/{filename}` | 不在 OpenAPI | 200（`image/jpeg`） | 404 |

通則：驗證錯誤一律回 400 `VALIDATION_ERROR`（不是 FastAPI 預設的 422，見 `backend/main.py`）；請求本文超過 8 MiB 由 middleware 拒絕（`backend/kernel/http_safety.py`）。

**外部服務**

| 服務 | 用途 | 設定 | 說明 |
|---|---|---|---|
| SMTP | 寄送密碼重設信 | `SMTP_HOST`、`SMTP_FROM`、`SMTP_PORT`（預設 starttls 587、ssl 465）、`SMTP_SECURITY`（`starttls` 或 `ssl`）、`SMTP_USER`、`SMTP_PASSWORD`（兩者須同有或同無） | 逾時 10 秒；未設定或不合法時 FR-M1-04 回 500；設定方式見 `docs/operations/external-services.md` E 節 |
| 檔案系統 | 頭像儲存 | `AVATAR_DIRECTORY`（預設 `instance/avatars`）、`AVATAR_PUBLIC_BASE_URL` | 部署時須掛載持久卷（`tests/test_docker_deployment.py`） |

## 4.1.6 模組非功能需求與限制

| 編號 | 需求 | 對應 PRD NFR | 現況與依據 |
|---|---|---|---|
| NFR-M1-01 | 會員與管理者憑證分離；JWT 搭配資料庫 session 可撤銷 | NFR-SEC-01 | 完成；`backend/kernel/security.py`、`backend/identity/service.py` |
| NFR-M1-02 | 會員資料以 token 中的 user_id 隔離，不信任前端傳入的使用者識別 | NFR-SEC-02 | 完成；他人資源回 404（`tests/test_pg_household.py`） |
| NFR-M1-03 | 請求上限 8 MiB、頭像 5 MiB；回應帶安全標頭，`/api/` 與 `/media/` 為 `Cache-Control: no-store` | NFR-SEC-03 | 完成；`tests/test_http_safety.py` |
| NFR-M1-04 | 限流在多 worker 下仍有效 | NFR-SEC-06 | 未做；Limiter 為 process 內記憶體（K05） |
| NFR-M1-05 | 日誌不記密碼、token、request body、Email | NFR-OBS-01 | 完成；`backend/kernel/observability.py`、`tests/test_observability.py` |
| NFR-M1-06 | SMTP 不可用時，登入、庫存、規則推薦、採買仍可用 | NFR-AVL-01 | 完成；只有忘記密碼受影響 |
| NFR-M1-07 | 同一會員的唯讀請求不互相序列化 | NFR-PERF-03 | 未做；`authorized()` 對 `users` 列下 `FOR UPDATE` |
| NFR-M1-08 | 回應時間、可用率的量化目標 | NFR-PERF-01、NFR-AVL-03 | 來源未載明（TBD） |

## 4.1.7 已知限制與未完成項目

| 項目 | 說明 | 依據 |
|---|---|---|
| 限流只在單一 process | 多 worker 或多副本時各自計數，暴力破解防護降低 | K05；PRD R-09 |
| 重設信沒有連結 | 信件只含 token，使用者須貼到「重設密碼」頁；PRD Q9 建議附連結並把 SMTP 檢查移到啟動時 | PRD FR-M1-04、Q9 |
| SMTP 未設定回 500 | 無論帳號是否存在；寄送在請求路徑同步執行，PRD §9.2 列「改背景寄送」為未做 | PRD §9、FR-M1-04 |
| 未實寄驗收 | 只有 SMTP 傳輸替身測試，真實收件待 G08 | `docs/operations/release-gates.md` G08 |
| 頭像公開、舊檔不清理 | `avatar_url` 對知道網址者公開；更新後舊檔留在磁碟 | K06 |
| 頭像上傳無功能測試 | 只有未登入 401 與安全標頭測試；重新編碼與大小限制無自動化測試 | 本檔 FR-M1-06 |
| 登入限流無測試 | PRD 附錄 B 標「無專屬測試」 | PRD 附錄 B |
| 通知非推播 | 只在 GET 時生成；缺效期的食材不提醒 | K13；PRD §3.2 |
| 沒有 refresh token、Email 驗證、變更 Email、刪除帳號、單帳號多裝置清單 | 程式中沒有對應端點；來源未載明是否規劃 | 程式碼 `backend/identity/router.py` |
| 已過期 session 的清理 | 來源未載明 | — |
| 前端 token 存於 `sessionStorage` | 同源 XSS 可讀 | K05 |
| 正式驗收 | 註冊、登入、登出、密碼、頭像、跨會員控制的實機驗收待執行 | `docs/operations/release-gates.md` §1 |

## 4.1.8 來源對照

| PRD 章節／其他來源 | 本檔位置 |
|---|---|
| PRD §6.1 FR-M1-01 ～ 12 | 4.1.3 各 FR 區塊 |
| PRD §5.2 US-M1-01 | FR-M1-01、02 驗收準則；SC-M1-01、02 |
| PRD §5.2 US-M1-02 | FR-M1-07 驗收準則；SC-M1-15 |
| PRD §5.2 US-M1-03 | FR-M1-08 驗收準則；SC-M1-16 |
| PRD §5.2 US-M1-04 | FR-M1-11、12 驗收準則；SC-M1-21、23 |
| PRD §3.2 非目標（多人共享、推播） | 4.1.1、4.1.7 |
| PRD §7 NFR-SEC-01 ～ 06、NFR-PERF-03、NFR-OBS-01、NFR-AVL-01 | 4.1.6 |
| PRD 附錄 B（M1 列） | 各 FR「驗證」欄；差異見 FR-M1-06 備註 |
| `docs/FreshChef_API_V1.3.5.yaml` | 4.1.5 軟體介面 |
| `docs/database/erd-and-dictionary.md`、`database/001_schema.sql` | 4.1.4 資料表 |
| `docs/operations/known-issues.md` K05、K06、K13 | 4.1.7 |
| `docs/operations/external-services.md` E 節 | 4.1.5 外部服務 |
| `docs/operations/release-gates.md` G03、G08 | 4.1.1、4.1.7 |
