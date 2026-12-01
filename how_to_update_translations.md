# How to update translations

Interface text for the lab UI lives in two JSON files:

- English: [`web/src/locales/en.json`](web/src/locales/en.json)
- Simplified Chinese: [`web/src/locales/zh-CN.json`](web/src/locales/zh-CN.json)

Both files use the same nested keys. A button labeled `Chat` is `nav.chat` in English and `nav.chat` in Chinese. Change the value on the right. Leave the key on the left alone.

```json
"nav": {
  "chat": "对话"
}
```

The app reads these files at startup through `web/src/i18n.ts`. After you save, refresh http://127.0.0.1:5173. Switch language from the sidebar footer, the phone header, or Settings. The choice is stored in the browser under `abr-locale`.

## Fix a wrong string

1. Find the English wording in `en.json`. Search for the sentence you see on screen.
2. Copy the key path. `shell.noAgent` is the `noAgent` field inside `shell`.
3. Open `zh-CN.json` and update that same path.
4. Keep every `{{name}}` placeholder, and keep the same names. `{{running}} of {{total}} robots running` stays `{{total}} 台中有 {{running}} 台正在运行`.
5. Refresh and switch to 中文 to check the screen.

Groups in both files:

| Key | What it covers |
|---|---|
| `nav` | Chat, Fleet, Runs, Settings |
| `common` | Buttons and words reused across pages |
| `roles` | manager, developer, operator, admin |
| `status` | Running, stopped, error, and the other run states |
| `shell` | Sidebar, live panel, command palette |
| `settings` | Settings page |
| `fleet` | Fleet page |
| `runs` | Runs list |
| `run` | Run detail |
| `robot` | A robot's live run page |
| `chat` | Chat page, including the suggestion chips |
| `ask` | Ask-the-agent dialog |
| `stop` | Stop-driver dialog |
| `approval` | Approval cards |
| `question` | The dialog where the assistant asks you multiple-choice questions |
| `artifact` | Artifact panel |
| `protocol` | Protocol download |
| `tools` | Labels on agent tool steps |
| `help` | Text in the question-mark help popovers. Each topic's **Learn more** link is in `web/src/lib/help.ts` |

Suggestion chips are arrays under `chat.suggestions`, one array per role (`manager`, `developer`, `operator`, `admin`). The chip text is what gets sent as the user's question, so keep each Chinese chip a question someone would actually ask.

## Robot and command words

Both locale files have a `terms` object. Those strings are the robot's own status and command words, such as `aspirate`, `pickUpTip`, and `running`. Copy them from the Opentrons app. Do not paraphrase.

Short step labels come from `command_type_summary.json`:

- English: `components/src/assets/localization/en/command_type_summary.json`
- Chinese: `app/src/assets/localization/zh/command_type_summary.json`

Run statuses are the `status_*` keys in `app/src/assets/localization/en/run_details.json` and `app/src/assets/localization/zh/run_details.json`. Longer command sentences are in `protocol_command_text.json` under `components/src/assets/localization/`. Deck words are in `deck_configuration.json` there, and shared buttons are in `app/src/assets/localization/en/shared.json` and `app/src/assets/localization/zh/shared.json`.

The lookup lowercases the word, turns `-`, `_`, `/`, and camelCase into spaces, then looks up `terms.<that phrase>`.

```json
"terms": {
  "pick up tip": "Pick up"
}
```

Chinese for that key is `拾取`. `pickUpTip` and `pick-up-tip` both look up `terms.pick up tip`. A missing term stays in English title case.

## Add a new interface string

Add the same key to both JSON files, then use it from the component:

```tsx
const { t } = useTranslation();
t("fleet.notReachable")
t("common.slot", { slot: where.slotName })
```

`web/` typechecks with `noUnusedLocals`. A key you add and never call is fine. An import you stop using will fail the check.

## Leave these as they are

- Assistant replies, chat titles the model wrote, protocol names, file names, logs, stack traces, and error details. Those are data, not catalog strings.
- The language names in `web/src/components/LanguageSwitch.tsx`: `English` and `中文`.
- Robot ids, run ids, Jira keys, and the word ABR.
