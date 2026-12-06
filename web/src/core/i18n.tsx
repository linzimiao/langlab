import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { anonymousId } from "./anonymous";
import { api } from "./api";
import type {
  GuidanceLanguage,
  LanguageRegistry,
  LanguageSettings,
  LanguageSettingsUpdate,
  LanguageSwitchRole,
  UiResolve,
} from "./types";

const UI_CACHE_KEY = "langlab.language.ui.v1";
const SETTINGS_CACHE_KEY = "langlab.language.settings.v1";

const BOOTSTRAP_ZH: Record<string, string> = {
  "app.title": "LangLab 语言实验室",
  "app.brand_subtitle": "语言实验室 · v0.7.0",
  "app.module_count": "{count} 模块 · 本地演示",
  "app.local_demo": "本地演示",
  "app.nav_aria": "学习与支持模块",
  "app.footer_demo":
    "演示素材：HQTS 播客片段（Listening · Segment 01）。许可状态为 unknown_public，仅在本地用于研究型演示，不对外分发；正式上线前须替换为已授权素材。",
  "app.footer_stage":
    "v0.7 R0：多语言底座——版本化语言包、学习者语言库、UI 文案回退、内容语言过滤与评估适配器注册表；不接翻译服务，不训练模型。",
  "nav.listening": "听力",
  "nav.speaking": "口语",
  "nav.reading": "阅读",
  "nav.writing": "写作",
  "nav.subtitles": "字幕",
  "nav.guidance": "引导",
  "nav.research": "研究",
  "nav.language": "语言",
  "status.mvp": "MVP",
  "status.skeleton": "骨架",
  "status.placeholder": "占位",
  "action.save": "保存",
  "action.cancel": "取消",
  "action.retry": "重试",
  "action.open": "打开",
  "action.close": "关闭",
  "guidance.title": "引导",
  "guidance.heading": "现在怎么练",
  "guidance.map": "全局地图",
  "guidance.explain": "当前解释",
  "guidance.research": "深度研究",
  "guidance.useful": "有用",
  "guidance.not_useful": "没用",
  "guidance.ask": "追问",
  "guidance.anchor_ask": "问引导",
  "guidance.open": "引导",
  "guidance.close": "收起引导",
  "guidance.empty": "打开听力、阅读、口语或写作页后，这里会显示当前素材的三层引导。",
  "guidance.hint_label": "系统主动提示 · 不打断播放",
  "guidance.loading": "正在冻结上下文快照…",
  "guidance.questions": "问题链",
  "guidance.snapshot": "快照",
  "guidance.hints_toggle": "主动提示",
  "guidance.ask_placeholder": "问：这里为什么这么说？",
  "guidance.message_you": "你",
  "guidance.message_guide": "Guide",
  "guidance.foot_hint_off": "提示已关闭",
  "page.listening.title": "听力工作台",
  "page.listening.subtitle": "同步播放器、四级对齐与标准/口语双字幕。",
  "page.speaking.title": "口语练习",
  "page.speaking.subtitle": "录音、按可观察特征评分并对比尝试。",
  "page.speaking.summary":
    "从听力对齐单元里挑一段音频，先听参考，再录下自己的模仿。浏览器只提取 16 维声学特征，默认不上传原始录音。",
  "page.reading.title": "阅读工作台",
  "page.reading.subtitle": "同一逐字稿的忠实、清洗与书面改写三层。",
  "page.reading.summary":
    "阅读文档直接来自听力片段的逐字稿与 alignment：忠实层保留口误、填充、缩略与连读；清洗层展开缩略并隐藏口语噪声；书面层用规则 / 金标适配器改写。",
  "page.writing.title": "写作工作台",
  "page.writing.subtitle": "把已学词、块、句写成有版本、可解释指标的草稿。",
  "page.writing.summary":
    "从听力、阅读、口语中挑选学过的词、语块和句子，按目标与兴趣生成写作任务。指标只依据可观察文本计算，反馈是可执行的规则建议。",
  "reading.mode.faithful": "忠实",
  "reading.mode.clean": "清洗",
  "reading.mode.rewritten": "书面改写",
  "reading.layer_label": "阅读文本层",
  "reading.hint.faithful": "保留填充词、自我修正、重复、缩略与连读弱读，token 时间戳可精准回听。",
  "reading.hint.clean": "展开缩略与连读，隐藏填充词、修正与重复，词序保持原样。",
  "reading.hint.written": "按词 / 块 / 句给出书面替代表达，保留核心含义；句级金标改写见对照视图。",
  "writing.start": "开始这个任务",
  "writing.save": "保存草稿",
  "writing.evaluate": "评估",
  "writing.insert": "插入草稿",
  "writing.source_jump": "回看锚点",
  "writing.research": "深度研究",
  "language.title": "语言设置",
  "language.subtitle":
    "选择界面根基语言与内容目标语言。stub 语言包用于证明：新增语言只需安装语言包与内容，不改模块代码。",
  "language.base": "根基语言",
  "language.base_hint": "可同时选择多个根基语言；主语言决定界面文案。",
  "language.target": "目标语言",
  "language.target_hint": "内容列表跟随当前目标语言过滤。",
  "language.ui": "界面语言",
  "language.proficiency": "熟练度",
  "language.primary": "主语言",
  "language.save": "保存语言设置",
  "language.saved": "语言设置已保存",
  "language.pack": "语言包",
  "language.status.active": "可用",
  "language.status.stub": "结构占位",
  "language.fallback": "回退",
  "language.fallback_chain": "回退链",
  "language.capabilities": "能力声明",
  "language.content": "内容预览",
  "language.content_empty": "该语言暂无内容。",
  "language.content_count": "{count} 条",
  "language.adapters": "评估适配器",
  "language.adapter.none": "暂无适配器，回退到根基语言。",
  "language.missing_demo": "缺 key 回退",
  "language.missing_hint": "未知 key 会显示回退文案并记录，不会让页面崩溃。",
  "language.missing_key": "缺失 key",
  "language.recorded": "已记录 {count} 个缺失 key",
  "language.native": "母语",
  "language.updated": "已更新",
  "language.unavailable": "语言服务暂不可用，显示缓存文案。",
  "language.quick_switch": "快捷切换",
  "language.warnings": "提示",
  "language.applied": "已应用",
  "language.explanation": "解释语言",
};

const DEFAULT_SETTINGS: LanguageSettings = {
  owner_type: "default",
  persisted: false,
  ui_language: "zh",
  base_language: "zh",
  target_language: "en",
  explanation_language: "zh",
  content_language: "en",
  base_languages: [
    {
      language: "zh",
      name: "Chinese",
      native_name: "中文",
      role: "base",
      proficiency: "native",
      is_primary: true,
      status: "active",
      since: "1970-01-01T00:00:00Z",
    },
  ],
  target_languages: [
    {
      language: "en",
      name: "English",
      native_name: "English",
      role: "target",
      proficiency: "intermediate",
      is_primary: true,
      status: "active",
      since: "1970-01-01T00:00:00Z",
    },
  ],
  fallback_chain: ["zh"],
  warnings: [],
  updated_at: null,
};

interface UiCache {
  language: string;
  base_language: string;
  messages: Record<string, string>;
  saved_at: string;
}

function readJson<T>(key: string): T | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function writeJson(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage may be unavailable in private mode */
  }
}

function shortHash(input: string): string {
  let hash = 0;
  for (let index = 0; index < input.length; index += 1) {
    hash = (hash * 31 + input.charCodeAt(index)) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

export function interpolate(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) =>
    vars[key] === undefined ? match : String(vars[key]),
  );
}

interface LanguageContextValue {
  ready: boolean;
  offline: boolean;
  registry: LanguageRegistry | null;
  settings: LanguageSettings;
  ui: UiResolve | null;
  messages: Record<string, string>;
  language: string;
  baseLanguage: string;
  targetLanguage: string;
  explanationLanguage: string;
  contentLanguage: string;
  guidanceLanguage: GuidanceLanguage;
  missingKeys: string[];
  t: (key: string, fallback?: string) => string;
  format: (
    key: string,
    vars: Record<string, string | number>,
    fallback?: string,
  ) => string;
  refresh: () => Promise<void>;
  updateSettings: (patch: LanguageSettingsUpdate) => Promise<LanguageSettings | null>;
  switchLanguage: (
    role: LanguageSwitchRole,
    language: string,
  ) => Promise<LanguageSettings | null>;
}

function defaultTranslate(key: string, fallback?: string): string {
  return fallback ?? BOOTSTRAP_ZH[key] ?? key;
}

const DEFAULT_CONTEXT: LanguageContextValue = {
  ready: false,
  offline: false,
  registry: null,
  settings: DEFAULT_SETTINGS,
  ui: null,
  messages: BOOTSTRAP_ZH,
  language: DEFAULT_SETTINGS.ui_language,
  baseLanguage: DEFAULT_SETTINGS.base_language,
  targetLanguage: DEFAULT_SETTINGS.target_language,
  explanationLanguage: DEFAULT_SETTINGS.explanation_language,
  contentLanguage: DEFAULT_SETTINGS.content_language,
  guidanceLanguage: "zh",
  missingKeys: [],
  t: defaultTranslate,
  format: (key, vars, fallback) => interpolate(defaultTranslate(key, fallback), vars),
  refresh: async () => undefined,
  updateSettings: async () => null,
  switchLanguage: async () => null,
};

const LanguageContext = createContext<LanguageContextValue>(DEFAULT_CONTEXT);

function guidanceTag(language: string): GuidanceLanguage {
  return language.startsWith("en") ? "en" : "zh";
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const cachedUi = useMemo(() => readJson<UiCache>(UI_CACHE_KEY), []);
  const cachedSettings = useMemo(
    () => readJson<LanguageSettings>(SETTINGS_CACHE_KEY),
    [],
  );
  const anon = useMemo(
    () => (typeof window === "undefined" ? "" : anonymousId()),
    [],
  );
  const [registry, setRegistry] = useState<LanguageRegistry | null>(null);
  const [settings, setSettings] = useState<LanguageSettings>(
    cachedSettings ?? DEFAULT_SETTINGS,
  );
  const [ui, setUi] = useState<UiResolve | null>(null);
  const [messages, setMessages] = useState<Record<string, string>>(
    cachedUi?.messages ?? BOOTSTRAP_ZH,
  );
  const [ready, setReady] = useState(false);
  const [offline, setOffline] = useState(false);
  const [missingKeys, setMissingKeys] = useState<string[]>([]);
  const reported = useRef<Set<string>>(new Set());

  const language = settings.ui_language;
  const baseLanguage = settings.base_language;
  const explanationLanguage = settings.explanation_language;
  const contentLanguage = settings.content_language;
  const targetLanguage = settings.target_language;

  const loadMessages = useCallback(async (next: LanguageSettings) => {
    const resolved = await api.languageUi({
      language: next.ui_language,
      base_language: next.base_language,
    });
    setUi(resolved);
    setMessages(resolved.messages);
    writeJson(UI_CACHE_KEY, {
      language: resolved.language,
      base_language: resolved.base_language,
      messages: resolved.messages,
      saved_at: new Date().toISOString(),
    } satisfies UiCache);
    setReady(true);
    setOffline(false);
    return resolved;
  }, []);

  const applySettings = useCallback(
    async (next: LanguageSettings) => {
      setSettings(next);
      writeJson(SETTINGS_CACHE_KEY, next);
      try {
        await loadMessages(next);
      } catch {
        setOffline(true);
      }
      return next;
    },
    [loadMessages],
  );

  const refresh = useCallback(async () => {
    try {
      const [nextRegistry, nextSettings] = await Promise.all([
        api.languageRegistry(),
        api.languageSettings(anon || undefined),
      ]);
      setRegistry(nextRegistry);
      await applySettings(nextSettings);
    } catch {
      setOffline(true);
    }
  }, [anon, applySettings]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const reportMissing = useCallback(
    (key: string) => {
      if (!ready || !anon) return;
      const id = `${language}:${key}`;
      if (reported.current.has(id)) return;
      reported.current.add(id);
      setTimeout(() => {
        setMissingKeys((current) =>
          current.includes(key) ? current : [...current, key],
        );
        void api
          .languageMissingKey({
            key,
            language,
            base_language: baseLanguage,
            anonymous_id: anon,
            client_event_id: `missing-ui-${shortHash(id)}`,
          })
          .catch(() => undefined);
      }, 0);
    },
    [anon, baseLanguage, language, ready],
  );

  const t = useCallback(
    (key: string, fallback?: string) => {
      const value = messages[key];
      if (value !== undefined) return value;
      reportMissing(key);
      return fallback ?? BOOTSTRAP_ZH[key] ?? key;
    },
    [messages, reportMissing],
  );

  const format = useCallback(
    (key: string, vars: Record<string, string | number>, fallback?: string) =>
      interpolate(t(key, fallback), vars),
    [t],
  );

  const updateSettings = useCallback(
    async (patch: LanguageSettingsUpdate) => {
      try {
        const next = await api.languageUpdateSettings({
          ...patch,
          anonymous_id: anon || undefined,
        });
        return await applySettings(next);
      } catch (cause) {
        setOffline(true);
        throw cause;
      }
    },
    [anon, applySettings],
  );

  const switchLanguage = useCallback(
    async (role: LanguageSwitchRole, nextLanguage: string) => {
      try {
        const next = await api.languageSwitch({
          role,
          language: nextLanguage,
          anonymous_id: anon || undefined,
        });
        return await applySettings(next);
      } catch (cause) {
        setOffline(true);
        throw cause;
      }
    },
    [anon, applySettings],
  );

  const value = useMemo<LanguageContextValue>(
    () => ({
      ready,
      offline,
      registry,
      settings,
      ui,
      messages,
      language,
      baseLanguage,
      targetLanguage,
      explanationLanguage,
      contentLanguage,
      guidanceLanguage: guidanceTag(explanationLanguage),
      missingKeys,
      t,
      format,
      refresh,
      updateSettings,
      switchLanguage,
    }),
    [
      ready,
      offline,
      registry,
      settings,
      ui,
      messages,
      language,
      baseLanguage,
      targetLanguage,
      explanationLanguage,
      contentLanguage,
      missingKeys,
      t,
      format,
      refresh,
      updateSettings,
      switchLanguage,
    ],
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  return useContext(LanguageContext);
}
