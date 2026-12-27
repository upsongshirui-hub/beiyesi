"""Explicit single-school settings; no default administrator or password."""
from dataclasses import dataclass, field
import os


@dataclass
class Settings:
    academy_examples: bool = field(default_factory=lambda: os.getenv("JINKE_ACADEMY_EXAMPLES", "").lower() == "true")
    document_storage: str = field(default_factory=lambda: os.getenv('JINKE_DOCUMENT_STORAGE', 'json').strip())
    narration_auto_storage: str = field(default_factory=lambda: os.getenv('JINKE_NARRATION_AUTO_STORAGE', 'json').strip())
    # Existing local installations keep the embedded runner until explicitly opted in.
    generation_execution: str = field(default_factory=lambda: os.getenv('JINKE_GENERATION_EXECUTION', 'embedded').strip())
    process_role: str = field(default_factory=lambda: os.getenv('JINKE_PROCESS_ROLE', 'web').strip())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./jinke.db"))
    tenant_id: str = field(default_factory=lambda: os.getenv("TENANT_ID", "ee966328-df20-4764-938d-4871025536c0"))
    tenant_name: str = field(default_factory=lambda: os.getenv("TENANT_NAME", "智商博学教学试点"))
    allowed_origins: list[str] = field(default_factory=lambda: [x.strip().rstrip("/") for x in os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",") if x.strip()])
    cookie_secure: bool = field(default_factory=lambda: os.getenv("COOKIE_SECURE", "false").lower() == "true")
    session_cookie: str = field(default_factory=lambda: os.getenv("SESSION_COOKIE", "jinke_session"))
    # Explicit environment labels prevent isolated acceptance accounts from
    # being mistaken for the ordinary teacher portal. Never infer from ports.
    portal_environment_label: str = field(default_factory=lambda: os.getenv("PORTAL_ENVIRONMENT_LABEL", ""))
    primary_portal_url: str = field(default_factory=lambda: os.getenv("PRIMARY_PORTAL_URL", ""))
    session_hours: int = 12
    activation_hours: int = 24
    login_limit: int = 8
    # 单 IP 限流要配合 scrypt(maxmem=128MB) 的成本考虑：过大会变成内存 DoS 入口。
    # 60 次/15 分钟足够正常办公网/教室共用出口，且把并发内存峰值限制在可控范围。
    login_ip_limit: int = field(default_factory=lambda: int(os.getenv("LOGIN_IP_LIMIT", "60")))
    login_window_seconds: int = 900
    # Invite-only unless both self-service and a usable SMS mode are explicit.
    registration_mode: str = field(default_factory=lambda: os.getenv("REGISTRATION_MODE", "invite").strip().lower())
    # Development codes are returned only to a loopback client, never by default.
    sms_mode: str = field(default_factory=lambda: os.getenv("SMS_MODE", "disabled").lower())
    registration_code_seconds: int = 300
    registration_resend_seconds: int = 60
    registration_phone_hour_limit: int = 5
    registration_ip_hour_limit: int = 30
    registration_verify_ip_limit: int = 60
    registration_verify_limit: int = 5
    max_upload_bytes: int = 5 * 1024 * 1024
    # Teaching material uploads have a separate limit from roster spreadsheets.
    # Chapter 8 is about 6.4 MB; 50 MB leaves room for ordinary image-rich DOCX.
    material_upload_bytes: int = field(default_factory=lambda: int(os.getenv("MATERIAL_UPLOAD_BYTES", str(50 * 1024 * 1024))))
    qmd_storage_dir: str = field(default_factory=lambda: os.getenv("QMD_STORAGE_DIR", "./backend/data/materials"))
    openai_api_key: str | None = field(default_factory=lambda: os.getenv("OPENAI_API_KEY") or os.getenv("GPT_API_KEY"))
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    # ⚠️ 默认值**不能是假模型名**：先前写 "gpt-6-astra"，界面于是显示一个根本不存在的模型
    # （教师"GPT 模型还是 4/6"的疑惑就是这么来的）。没配置就老实留空，由界面显示"未配置"，
    # 真名由运维在 .env 里给（当前用的是百炼上的模型，见 GPT_MODEL）。
    gpt_model: str = field(default_factory=lambda: os.getenv("GPT_MODEL", ""))
    # 智慧讲解配音：当前使用阿里云百炼 CosyVoice，密钥只存服务端。
    dashscope_api_key: str | None = field(default_factory=lambda: os.getenv("DASHSCOPE_API_KEY"))
    dashscope_ws_url: str = field(default_factory=lambda: os.getenv("DASHSCOPE_WS_URL", ""))
    tts_model: str = field(default_factory=lambda: os.getenv("TTS_MODEL", "cosyvoice-v2"))
    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", "longxiaochun_v2"))
    deepseek_api_key: str | None = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY"))
    deepseek_base_url: str = field(default_factory=lambda: os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"))
    deepseek_model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"))
    # 模型用量告警阈值：单个自然日的 total tokens 上限。0（默认）表示不告警。
    # 本平台只告警、不限制用量，因此这里没有"超限阻断"的开关。
    usage_daily_token_warning: int = field(
        default_factory=lambda: int(os.getenv("USAGE_DAILY_TOKEN_WARNING", "0") or 0))
    # 公开发布前内容快检的运营方规则文件（JSON：blocked_words / blocked_patterns）。
    # 不配置则只做机械检查（控制字符）；配置了却读不出来会失败关闭。
    content_review_rules_path: str | None = field(
        default_factory=lambda: os.getenv("CONTENT_REVIEW_RULES_PATH") or None)
    # 确认前成本预估用的混合单价（JSON：currency / input_per_million / output_per_million）。
    # 未配置时预估只给块数、批数与调用区间，费用标注为"未配置单价表"。
    model_price_table_path: str | None = field(
        default_factory=lambda: os.getenv("MODEL_PRICE_TABLE_PATH") or None)
    # 凭据解析链的运营方覆盖表（T7.2 / §2.7）：JSON，形如
    #   {"capability:lesson.plan": {"env": "SCHOOL_A_OPENAI_KEY"},
    #    "organization:<tenant>": {"env": "SCHOOL_B_DEEPSEEK_KEY"}}
    # **只记录环境变量名，磁盘上不出现密钥**——这样就不必先解决"密钥加密存储"。
    credentials_path: str | None = field(
        default_factory=lambda: os.getenv("CREDENTIALS_PATH") or None)
    # 媒体层（T5.7，§2.9 补记已把"对象存储"收窄为"独立媒体存储层"）：视频/图片按内容哈希
    # 存这个目录，**不进 JSON 目录**。对象存储按 §4.5 的 C 档可替换后续接入。
    media_storage_dir: str = field(
        default_factory=lambda: os.getenv("MEDIA_STORAGE_DIR", "./backend/data/media"))
    # 扫描页 OCR 队列（T1.1）：平台把待识别页排进这里，命令行工人
    # （tools/ocr_worker.py）处理后把结果写回同一目录。相对路径按**仓库根**解析。
    ocr_queue_dir: str = field(
        default_factory=lambda: os.getenv("OCR_QUEUE_DIR", "./backend/data/ocr-queue"))
    # 视频生成是异步、分钟级、按量计费的能力（§2.9 F1：教师按需触发，不生成不影响发布）。
    video_model: str = field(default_factory=lambda: os.getenv("VIDEO_MODEL", "wanx2.1-t2v-turbo"))
    video_size: str = field(default_factory=lambda: os.getenv("VIDEO_SIZE", "1280*720"))
    video_timeout_seconds: int = field(
        default_factory=lambda: int(os.getenv("VIDEO_TIMEOUT_SECONDS", "900") or 900))
    # 讲稿时长估算用的语速（每秒字符数）。默认 4.5 是中文配音的常用经验值，
    # 运营方可按实际音色调整；它只影响"预估"，不影响真实生成的音频。
    narration_chars_per_second: float = field(
        default_factory=lambda: float(os.getenv("NARRATION_CHARS_PER_SECOND", "4.5") or 4.5))
    # 自动重做的月度提醒阈值（T5.4 / §2.8 E3）。0 = 只报月度合计、不提醒。
    # 只提醒，不限制——E3 明确"只告警不封顶"。
    narration_auto_redo_monthly_warning: int = field(
        default_factory=lambda: int(os.getenv("NARRATION_AUTO_REDO_MONTHLY_WARNING", "0") or 0))
