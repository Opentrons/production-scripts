# How to update translations

Interface text for the lab UI lives in two JSON files:

- English: [`web/src/locales/en.json`](web/src/locales/en.json)
- Simplified Chinese: [`web/src/locales/zh-CN.json`](web/src/locales/zh-CN.json)

Both files use the same nested keys. A button labeled **Chat** is `nav.chat` in English and `nav.chat` in Chinese. Change the value on the right, and leave the key on the left unchanged.

```json
"nav": {
	"chat": "对话"
}
```

The app reads these files at startup through `web/src/i18n.ts`. After you save, refresh `http://127.0.0.1:5173`. Switch languages from the sidebar footer, the phone drawer, or **Settings**. The browser stores your choice under `abr-locale`.

## Fix a wrong string

Follow these steps to update an existing string:

1. Search `web/src/locales/en.json` for the English text you see on screen.
2. Copy the key path. For example, `shell.noAgent` points to the `noAgent` field inside `shell`.
3. Open `web/src/locales/zh-CN.json` and update that same key path.
4. Keep every `{{name}}` placeholder and its exact name. For example, `{{running}} of {{total}} robots running` stays `{{total}} 台中有 {{running}} 台正在运行`.
5. Refresh the browser and switch to **中文** to check the screen.

These 29 top-level groups appear in both files. List them from `en.json` with `python3 -c 'import json; print(list(json.load(open("web/src/locales/en.json")).keys()))'`:

| Key | What it covers |
|---|---|
| `nav` | Navigation labels: **Chat**, **Fleet**, **Runs**, **Automations**, **Custom drivers**, **Reports**, and **Settings** |
| `robots` | Robot page header, personal notes, and robot metadata |
| `automations` | Automations list, wizard steps, release watcher, and parameter overrides |
| `customDrivers` | Custom drivers list, one-page editor, loop modes, camera settings, and agent builder chat |
| `schedule` | Human-readable cron and repeat descriptions |
| `reports` | Reports list, filters, and downloads |
| `common` | Buttons and labels reused across pages |
| `roles` | Role names: `manager`, `developer`, `operator`, and `admin` |
| `status` | Running, stopped, error, and other run states |
| `shell` | Sidebar, mobile drawer, chat menu, live panel, and command palette |
| `auth` | Sign-in and account registration screens |
| `settings` | Settings page |
| `fleet` | Fleet list, robot cards, and add-robot dialog |
| `odd` | Live touchscreen stream toolbar, control handoff, and DevTools labels |
| `terminal` | Browser SSH terminal tabs and status messages |
| `panel` | Side panel tabs and empty states |
| `runs` | Runs list and filters |
| `run` | Run detail view, steps, errors, and logs |
| `robot` | Live run card on a robot page |
| `chat` | Chat page, title editing, and suggestion chips |
| `ask` | Ask-the-agent dialog |
| `stop` | Stop-driver confirmation dialog |
| `approval` | Approval cards for gated tool calls |
| `question` | Multiple-choice question dialog opened by the assistant |
| `artifact` | Attached report viewer and download controls |
| `protocol` | Protocol source download |
| `tools` | Labels on agent tool activity rows |
| `help` | Text in the question-mark help popovers. Each topic's **Learn more** link lives in `web/src/lib/help.ts` |
| `terms` | Robot status and command words copied from the Opentrons app |

Suggestion chips live in arrays under `chat.suggestions`, with one array per role (`manager`, `developer`, `operator`, and `admin`). The chip text is sent directly as the user's question, so write each Chinese chip as a natural question.

## Robot and command words

Both locale files have a `terms` object for the robot's own status and command words, such as `aspirate`, `pickUpTip`, and `running`. Copy those strings from the Opentrons app instead of paraphrasing them.

Locate the source strings in the Opentrons repository:

- Short step labels: `components/src/assets/localization/en/command_type_summary.json` and `app/src/assets/localization/zh/command_type_summary.json`.
- Run statuses (`status_*` keys): `app/src/assets/localization/en/run_details.json` and `app/src/assets/localization/zh/run_details.json`.
- Longer command sentences: `protocol_command_text.json` under `components/src/assets/localization/`.
- Deck words: `deck_configuration.json` under `components/src/assets/localization/`.
- Shared buttons: `app/src/assets/localization/en/shared.json` and `app/src/assets/localization/zh/shared.json`.

The lookup lowercases the word, replaces `-`, `_`, `/`, and camelCase boundaries with spaces, and looks up `terms.<that phrase>`.

```json
"terms": {
	"pick up tip": "Pick up"
}
```

The Chinese value for that key is `拾取`. Both `pickUpTip` and `pick-up-tip` resolve to `terms.pick up tip`. Any missing term falls back to English title case.

## Add a new interface string

Add the same key to both JSON files, then call `t` from the component:

```tsx
const { t } = useTranslation();
t("fleet.notReachable");
t("common.slot", { slot: where.slotName });
```

`web/` typechecks with `noUnusedLocals`. An unused translation key passes typecheck, while an unused import fails it.

## Leave these strings untranslated

Do not move these strings into the locale files:

- Assistant replies, model-generated chat titles, protocol names, file names, logs, stack traces, and error details. Those values are runtime data, not catalog strings.
- The language names in `web/src/components/LanguageSwitch.tsx`: `English` and `中文`.
- Robot IDs, run IDs, Jira keys, and the word `ABR`.
