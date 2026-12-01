const FEATURE_GUIDE = "https://opentrons.atlassian.net/wiki/spaces/~712020a185733da9924112898d595995736a41/pages/6686736385/ABR+app+feature+guide";
const USER_GUIDE = "https://opentrons.atlassian.net/wiki/spaces/~712020a185733da9924112898d595995736a41/pages/6716260358/ai-abr+developer+and+user+guide";

/** Each topic's text is `help.topics.<topic>` in the locale files. */
export const HELP = {
  signIn: `${FEATURE_GUIDE}#Sign-in-and-accounts`,
  chat: `${FEATURE_GUIDE}#Chat-with-the-orchestrator`,
  approval: `${USER_GUIDE}#Chat`,
  fleet: `${FEATURE_GUIDE}#Fleet`,
  driver: `${FEATURE_GUIDE}#Robot-page`,
  notes: `${FEATURE_GUIDE}#Robot-page`,
  touchscreen: `${FEATURE_GUIDE}#Side-panel%3A-touchscreens%2C-terminals-and-activity`,
  sidePanel: `${FEATURE_GUIDE}#Side-panel%3A-touchscreens%2C-terminals-and-activity`,
  runs: `${FEATURE_GUIDE}#Runs`,
  protocolRun: `${FEATURE_GUIDE}#Protocol-run-detail`,
  driverRun: `${FEATURE_GUIDE}#Driver-run-detail`,
  askAgent: `${FEATURE_GUIDE}#Ask-agent`,
  automations: `${FEATURE_GUIDE}#Automations`,
  release: `${USER_GUIDE}#Automations`,
  parameters: `${USER_GUIDE}#Automations`,
  customDrivers: `${FEATURE_GUIDE}#The-24%2F7-loop`,
  reports: `${FEATURE_GUIDE}#Reports`,
  settings: `${FEATURE_GUIDE}#Settings-and-language`,
} as const;

export type HelpTopic = keyof typeof HELP;
