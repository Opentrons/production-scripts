# User accounts: registration, login, and per-user data

Branch: `feat/user-auth`. Roles are out of scope: they stay as they are, and every new account gets
the default role.

## Goal

People register with a username and password, log in, and see only their own chats, artifacts,
automations, robot notes, pins and preferences. The fleet, runs, robots and the live feed stay
shared.

## Where things stand

- `POST /api/session` (`api.py:154`) exchanges a raw token from a hand-edited `users.json`
  (`auth.py`) for an 8-hour `abr_session` cookie. There are no passwords, no registration, and no
  login page.
- `current_user` (`api.py:49-60`) falls back to the OS user when there is no valid cookie, so every
  request is authenticated.
- Migration 2 (`store.py:78`) deliberately dropped `conversations.user_id`: chats are one shared pool.
- Artifacts, robot notes and automations record `created_by` as a display label, never as a user id,
  and no query filters on it.
- Pins exist only for robots, in `localStorage["fleet.pins"]` (`RobotMenu.tsx:23-40`).
- Live chat turns (`stream._live`) and sub-agent jobs (`jobs._jobs`) are keyed only by conversation
  id. Anyone can rejoin or stop any stream.

## Decisions

| Topic | Decision |
|---|---|
| Credentials | Username and password, hashed with stdlib `hashlib.scrypt` and a per-user salt. No new dependencies. |
| Registration | Open: anyone who can reach the app. |
| Existing data | The first account registered claims every unowned chat, artifact, note and automation. |
| Per-user | Chats, artifacts, automations, robot notes, pins, preferences. |
| Pinnable | Robots and chats. |
| Not owned | Fleet, runs, robot cache, live feed, the headless agents' `chats`/`messages` tables, CLI conversations. |
| Roles | Column kept; new users get `ABR_DEFAULT_ROLE` (default `operator`), so existing role gates keep working. No UI for roles. |
| Not found vs. forbidden | Another user's resource returns 404, not 403, so ids do not leak. |

## Data model

### `orchestrator.db` (append to `_MIGRATIONS` in `store.py`)

**Migration 9: users**

```sql
CREATE TABLE users (
  id TEXT PRIMARY KEY,                       -- the lowercased username; never changes
  name TEXT NOT NULL,                        -- display name, defaults to username
  password_hash TEXT NOT NULL,               -- scrypt$n$r$p$salt_hex$hash_hex
  role TEXT NOT NULL DEFAULT 'operator',
  prefs TEXT NOT NULL DEFAULT '{}',          -- {"locale", "timezone", "panel"}
  created_at TEXT NOT NULL
);
```

`sessions` keeps `token` (a sha256 digest), `user_id` and `expires_at`. `user_for_session` joins
`users`, so renames and deleted accounts take effect immediately. The copied `role` and `name`
columns stop being read.

**Migration 10: ownership and pins**

As built, artifacts have no owner column: every artifact belongs to a chat, so it is scoped by
joining `conversations.owner_id`. The owner columns have no foreign key, because owners only come
from logged-in sessions and users are never deleted.

```sql
ALTER TABLE conversations ADD COLUMN owner_id TEXT;
ALTER TABLE robot_notes   ADD COLUMN owner_id TEXT;
CREATE INDEX idx_conversations_owner ON conversations(owner_id, updated_at);
CREATE INDEX idx_robot_notes_owner   ON robot_notes(owner_id, robot);

CREATE TABLE pins (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('robot', 'chat')),
  target TEXT NOT NULL,                      -- robot name or conversation id
  created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, kind, target)
);
```

`owner_id` is nullable: NULL means "not yet claimed" (data from before this change). Nothing serves
NULL-owner rows to the web except through the claim below.

`delete_conversation` also deletes that chat's pins and its `agent_sessions`/`agent_messages` rows.
It does not delete the SDK session rows today.

### `registry.db` (`abr_runner/migrations/006_automation_owner.sql`)

```sql
ALTER TABLE automations ADD COLUMN owner_id TEXT;
CREATE INDEX idx_automations_owner ON automations(owner_id);
```

This database has no `users` table, so the column has no foreign key. Ownership only controls who
sees and edits an automation. `automations.tick` still fires every enabled automation, whoever owns
it.

### Claiming existing data

`register` runs inside `BEGIN IMMEDIATE`. If `users` was empty before the insert, it runs
`UPDATE ... SET owner_id = :new WHERE owner_id IS NULL` on `conversations`, `artifacts` and
`robot_notes`, and then on `automations` in `registry.db`. The two databases cannot share one
transaction, so the claim on `registry.db` must be safe to run again: the startup hook re-runs it
whenever exactly one user exists.

## Backend

### Password and account helpers (`abr_orchestrator/auth.py`)

`auth.py` is rewritten around the `users` table. The `users.json` token code and the unused cookie
helpers (lines 61-102) are deleted.

- `hash_password(pw) -> str` and `verify_password(pw, stored) -> bool` use scrypt with `n=2**14`,
  `r=8` and `p=1`, a 16-byte salt, and `hmac.compare_digest`.
- Validation: the username is lowercased and must be 3-32 characters of `[a-z0-9._-]`. It is the
  user id, so existing labels such as `requested_by = "maria (operator)"` stay readable. The
  password is at least 8 characters.
- Lookups on unknown users still run a dummy verify, so response time does not reveal which
  usernames exist.
- An in-memory failure counter per username and IP locks login for 60 s after 5 failures. It is
  small, and good enough for an internal tool.

### Store functions (`store.py`)

- `create_user`, `user_by_username`, `get_user`, `update_user(name=, prefs=)`, `set_password`
- `claim_unowned(con, user_id)`
- `list_pins(user)`, `add_pin(user, kind, target)`, `remove_pin(user, kind, target)`
- Ownership is a required argument on these, not a separate check:
  - `ensure_conversation(state, conv_id, robot, owner)` inserts with the owner. If the id already
    exists under another owner, it raises `StoreError(404)`. The client chooses conversation ids,
    so this check is required.
  - `list_conversations(state, owner, robot=None)`
  - `_get_conversation(state, conv_id, owner=None)`: `owner=None` is for internal callers only
    (jobs, stream).
  - `messages_for`, `rename_conversation`, `delete_conversation` take an `owner`.
  - `save_artifact(..., owner_id)`, `list_artifacts(state, owner, q)`, `get_artifact(state, id, owner)`
  - `list_notes(state, robot, owner)`, `add_note(..., owner_id)`, `update_note(..., owner)`,
    `delete_note(..., owner)`
- Update the module docstring, which says chats have no per-user ownership.

The same change goes into `abr_runner/automations.py`: `list_automations(state, owner)`, and
`get_automation`, `save_automation` and `delete_automation` take an owner. `tick` keeps using an
unscoped internal list.

### API (`api.py`)

**Authentication**
- `current_user` drops the `_local_user()` fallback and raises `401` when there is no valid session.
- `_session_user` returns `None` instead of falling back.
- The `ABR_ROLE` and `getpass` path is kept only for the CLI (`cli.py`).

**Endpoints**

| Method and path | Body | Notes |
|---|---|---|
| `POST /api/users` | `{username, password, name?}` | Registers, claims data if first, sets the cookie, returns the user. 409 if the username is taken. |
| `POST /api/session` | `{username, password}` | Logs in; replaces the token login. 401 on bad credentials, 429 when locked. |
| `DELETE /api/session` | none | Unchanged. |
| `GET /api/me` | none | `{id, name, role}`; `prefs` is added in step 3. |
| `PATCH /api/me` | `{name?, prefs?}` | `prefs` is merged, and only known keys are accepted. |
| `POST /api/me/password` | `{current, new}` | Changing the password also drops this user's other sessions. |
| `GET /api/pins` | none | Returns `[{kind, target}]`. |
| `PUT` and `DELETE /api/pins/{kind}/{target}` | none | A chat pin checks that the user owns the conversation. A robot pin checks that the robot is in the fleet. |

**Endpoints to scope.** Each of these stops discarding the user (`del user`) and passes it to the
store:

- `/api/chat` and `/api/chat/{id}/stream` (GET and DELETE): check ownership before `live_turn` or
  `stop_turn`.
- `/api/conversations*`, including `/jobs`.
- `/api/robots` and `/api/robots/{robot}`: chat counts and lists cover the user's own chats only.
- `/api/robots/{robot}/notes*`
- `/api/automations*`, including `/run`.
- `/api/artifacts*`

**WebSockets.** `/api/fleet/{robot}/odd-screen` and `/terminal` close with code `4401` when there is
no valid session. Today the terminal socket opens SSH for anyone.

### Agent and background paths

- `tools.py`:
  - Saving an artifact passes `actor.user_id` as `owner_id`.
  - The `robot_notes` tool (line 611) returns only the actor's notes.
  - Saving a note through an approval sets the owner to the requesting user.
- `agent.py:232`: the prompt snapshot lists only the current user's notes about the robot.
- `jobs.py:122` replaces the `list_conversations` scan with `_get_conversation(state, conv_id)`.
  The job already carries its user.
- `jobs.py:70` builds the job user from the `users` row, not `name=user_id`.

### Password reset

There is no email, so an admin resets a password from the server:
`python -m abr_orchestrator reset-password <username>` prompts for the new password and drops that
user's sessions.

## Frontend (`web/src`)

**Routing** (`router.tsx`)
- The root route renders a bare `<Outlet/>`.
- New public routes are `/login` and `/register`.
- All existing routes move under an authenticated layout route that renders `<Shell/>`. Its
  `beforeLoad` calls `queryClient.ensureQueryData(["me"])` and redirects to
  `/login?redirect=<path>` on 401.

**Pages**
- `pages/Login.tsx` and `pages/Register.tsx` are small forms built from the existing shadcn inputs
  and buttons.
- Errors are inline: "username taken", "wrong username or password", "too many attempts".
- After login, the app navigates to `redirect` or `/chat`.

**API wrapper** (`lib/api.ts`)
- `read()` treats a 401 as a session error: it clears the query cache and navigates to `/login`.
- New calls: `register`, `login`, `logout`, `updateMe`, `changePassword`, `pins`, `pin` and `unpin`.

**Session** (`session.tsx`)
- Adds `login`, `register` and `logout`.
- Logout calls `queryClient.clear()`, so the next person on the same browser never sees cached chats.
- The sidebar footer (`Shell.tsx:197-202`) gets a "Log out" item.

**Pins**
- `usePins()` in `RobotMenu.tsx` reads `["pins"]` through React Query and updates optimistically.
- On first load after login, any `localStorage["fleet.pins"]` entries are uploaded once, and then
  the key is removed.
- Chats get a pin and unpin action in the sidebar row menu and the chat header.
- The sidebar (`Shell.tsx:171-196`) shows a "Pinned" group above recent chats.

**Preferences**
- Locale (`i18n.ts`), time zone (`Settings.tsx`) and panel tabs (`panel.tsx`) read from
  `me.prefs`, falling back to `localStorage`.
- Changes are written with `PATCH /api/me`.
- `localStorage` stays as a cache so the login page uses the last language.
- Settings gets "Display name" and "Change password".

**i18n.** Add `auth.*` keys (login, register, logout, errors, password) and `shell.pinned` to
`locales/en.json` and `locales/zh-CN.json`, following `how_to_update_translations.md`.

## Tests

- `tests/test_store.py`:
  - hash and verify round trip, and wrong-password rejection
  - migrating a v8 database that holds data: rows end up with NULL owners and the first user
    claims them
  - pins, including cascade on conversation delete
- `tests/test_api.py`:
  - Replace `_login(token)` with register and log in. Drop the `users.json` fixture.
  - A request without a cookie gets 401 on every scoped route, and the WebSocket closes with 4401.
  - Two users, A and B. B gets 404 when it tries to read, rename, delete, stream, stop or check
    jobs on A's chat. It also gets 404 on A's artifact and download, A's note and A's automation.
  - B posting to `/api/chat` with A's conversation id gets 404.
  - `/api/robots` counts are per user.
  - Pins: add, list and remove; a pin on someone else's chat is rejected.
  - Prefs are merged; changing the password drops other sessions; lockout returns 429.
  - Update the assertion at line 345, which expects to see every conversation.

## Docs and deploy

- `README.md`: first run means opening the app and registering; the first account inherits existing
  chats.
- `example.env`: add `ABR_DEFAULT_ROLE`; remove `ABR_USERS` and `ABR_ROLE` from web setup.
- Delete `deploy/config-examples/users.json` and `WebConfig.users_file` (`model.py:20,111`).
- Update `docs/orchestrator/FRONTEND_GAPS.md:194`, which documents the OS-user fallback.

## Order of work

Each step is one reviewable PR into `feat/user-auth`, or straight to `main`:

1. **Accounts:**
   - users migration and password helpers
   - register, login, logout and me
   - remove the fallback and require auth on the WebSockets
   - reset-password command and tests

   The app is usable after this with shared data.
2. **Ownership:**
   - migration 10, `006_automation_owner.sql` and the claim
   - scope the store and every endpoint
   - stream, jobs and agent note scoping
   - isolation tests
3. **Pins and prefs (backend):** pins table and endpoints, and `PATCH /api/me`.
4. **Frontend:** login and register, route guard, 401 handling, logout, pins (robots and chats),
   prefs, Settings, i18n.
5. **Cleanup:** docs, `example.env`, and remove the token and `users.json` path.

## Open points

- **Private notes.** A robot note written by one person will no longer reach anyone else's agent or
  view. If notes about shared robots should stay shared, keep `robot_notes` unowned and only record
  `owner_id` as the author for edit and delete rights.
- **Automations run on shared robots.** If B does not see A's automation, B will see runs that seem
  to come from nowhere. The run's `requested_by` still names the automation and its owner; consider
  a read-only "others' automations" list later.
- **Session length.** It stays at 8 hours. A "remember me" option for 30 days is a small follow-up.
- **CLI chats** (`cli:<user>`) have no owner and do not appear in the web UI. That is unchanged.
