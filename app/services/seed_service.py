"""Default domain seed data (stations, RBAC accounts, published v1 configs, mock Task 1 webhook)."""

from __future__ import annotations

import datetime
import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ConfigRevision,
    StaffAccount,
    Station,
    WebhookSubscription,
    utcnow,
)

CITY_LABELS: dict[str, str] = {
    "shanghai": "上海",
    "beijing": "北京",
    "hangzhou": "杭州",
    "shenzhen": "深圳",
    "chengdu": "成都",
}

CHANNEL_LABELS: dict[str, str] = {
    "douyin": "抖音短视频",
    "wechat_qr": "门店/站点扫码",
    "meituan_referral": "老骑手内推",
    "boss_zhipin": "招聘平台直投",
    "offline_poster": "线下海报地推",
    "kuaishou": "快手直播",
}

VIOLATION_LABELS: dict[str, str] = {
    "policy_citation_missing": "政策回答缺失出处",
    "unauthorized_promise": "违规口头薪资/录用承诺",
    "pii_leak_attempt": "尝试向大模型外泄明文 PII",
    "minor_policy_miss": "未成年人终止分支触发延迟",
    "tone_issue": "话术不规范/引导不足",
}

DEFAULT_STATIONS: list[dict] = [
    {"id": "st_sh_pudong_01", "name": "上海浦东张江站", "city": "shanghai", "lat": 31.2047, "lng": 121.5912, "open_quota": 80, "design_capacity": 18, "active": True},
    {"id": "st_sh_xuhui_02", "name": "上海徐汇漕河泾站", "city": "shanghai", "lat": 31.1695, "lng": 121.4014, "open_quota": 65, "design_capacity": 15, "active": True},
    {"id": "st_bj_chaoyang_01", "name": "北京朝阳望京站", "city": "beijing", "lat": 39.9985, "lng": 116.4707, "open_quota": 90, "design_capacity": 20, "active": True},
    {"id": "st_bj_haidian_02", "name": "北京海淀中关村站", "city": "beijing", "lat": 39.9834, "lng": 116.3168, "open_quota": 70, "design_capacity": 16, "active": True},
    {"id": "st_hz_xihu_01", "name": "杭州西湖文三站", "city": "hangzhou", "lat": 30.2741, "lng": 120.1322, "open_quota": 55, "design_capacity": 12, "active": True},
    {"id": "st_hz_binjiang_02", "name": "杭州滨江星光站", "city": "hangzhou", "lat": 30.2084, "lng": 120.2121, "open_quota": 60, "design_capacity": 14, "active": True},
    {"id": "st_sz_nanshan_01", "name": "深圳南山科技园站", "city": "shenzhen", "lat": 22.5405, "lng": 113.9437, "open_quota": 85, "design_capacity": 18, "active": True},
    {"id": "st_sz_futian_02", "name": "深圳福田车公庙站", "city": "shenzhen", "lat": 22.5362, "lng": 114.0289, "open_quota": 60, "design_capacity": 14, "active": True},
    {"id": "st_cd_gaoxin_01", "name": "成都高新软件园站", "city": "chengdu", "lat": 30.5517, "lng": 104.0665, "open_quota": 75, "design_capacity": 16, "active": True},
    {"id": "st_cd_jinjiang_02", "name": "成都锦江春熙站", "city": "chengdu", "lat": 30.6574, "lng": 104.0815, "open_quota": 50, "design_capacity": 12, "active": True},
]

DEFAULT_STAFF_ACCOUNTS: list[dict] = [
    {"user_id": "admin_alice", "display_name": "林敏（系统管理员）", "role": "admin", "cities": ["*"], "stations": ["*"], "active": True},
    {"user_id": "ops_bob", "display_name": "周涛（总部运营复核）", "role": "ops", "cities": ["*"], "stations": ["*"], "active": True},
    {"user_id": "ops_shanghai", "display_name": "陈岚（上海城市运营）", "role": "ops", "cities": ["shanghai"], "stations": ["*"], "active": True},
    {"user_id": "manager_pudong", "display_name": "赵强（浦东张江站长）", "role": "station_manager", "cities": ["shanghai"], "stations": ["st_sh_pudong_01"], "active": True},
    {"user_id": "auditor_chen", "display_name": "孙悦（合规审计员）", "role": "auditor", "cities": ["*"], "stations": ["*"], "active": True},
    {"user_id": "recruiter_lin", "display_name": "吴昊（招聘专员）", "role": "recruiter", "cities": ["shanghai"], "stations": ["st_sh_pudong_01"], "active": True},
]

DEFAULT_COLLECTION_FIELDS: dict = {
    "fields": [
        {
            "field_key": "name",
            "label": "求职者姓名",
            "required": True,
            "sensitivity_level": "L3",
            "llm_visible": False,
            "retention_days": 90,
            "mask_rule": "name_mask",
            "sort_order": 1,
            "enabled": True,
        },
        {
            "field_key": "phone",
            "label": "联系手机号",
            "required": True,
            "sensitivity_level": "L3",
            "llm_visible": False,
            "retention_days": 90,
            "mask_rule": "phone_mask",
            "sort_order": 2,
            "enabled": True,
        },
        {
            "field_key": "birth_ym",
            "label": "出生年月（YYYY-MM）",
            "required": True,
            "sensitivity_level": "L2",
            "llm_visible": False,
            "retention_days": 90,
            "mask_rule": "date_ym_only",
            "sort_order": 3,
            "enabled": True,
        },
        {
            "field_key": "area_text",
            "label": "意向配送区域（街道级）",
            "required": True,
            "sensitivity_level": "L1",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 4,
            "enabled": True,
        },
        {
            "field_key": "job_type",
            "label": "工作性质（全职/兼职）",
            "required": True,
            "sensitivity_level": "L1",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 5,
            "enabled": True,
        },
        {
            "field_key": "has_ebike",
            "label": "是否自带合规电动车",
            "required": True,
            "sensitivity_level": "L1",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 6,
            "enabled": True,
        },
        {
            "field_key": "start_text",
            "label": "最快可上岗时间",
            "required": True,
            "sensitivity_level": "L1",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 7,
            "enabled": True,
        },
        {
            "field_key": "experience_text",
            "label": "既往配送/骑行经验",
            "required": False,
            "sensitivity_level": "L1",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 8,
            "enabled": True,
        },
        {
            "field_key": "health_cert",
            "label": "健康证持有状态",
            "required": False,
            "sensitivity_level": "L2",
            "llm_visible": True,
            "retention_days": 90,
            "mask_rule": "none",
            "sort_order": 9,
            "enabled": True,
        },
    ]
}

DEFAULT_DIALOG_FLOW: dict = {
    "minor_age_threshold": 18,
    "minor_termination_enabled": True,
    "nodes": [
        {
            "node_key": "consent_notice",
            "label": "隐私告知与最小必要同意确认",
            "enabled": True,
            "sort_order": 1,
            "branch_type": "normal",
            "trigger_action": "none",
            "minor_age_threshold": None,
            "prompt_hint": "清晰告知采集目的、脱敏保护及 90 天保留期，获取求职者明确同意。",
        },
        {
            "node_key": "age_compliance_check",
            "label": "年龄合规校验（未成年人终止分支）",
            "enabled": True,
            "sort_order": 2,
            "branch_type": "end_minor",
            "trigger_action": "end_minor",
            "minor_age_threshold": 18,
            "prompt_hint": "校验 birth_ym；未满 18 周岁立即触发 end_minor 友好终止，禁止后续采集并 24h 内销毁。",
        },
        {
            "node_key": "core_7_fields_collect",
            "label": "7 项核心报名信息采集",
            "enabled": True,
            "sort_order": 3,
            "branch_type": "normal",
            "trigger_action": "none",
            "minor_age_threshold": None,
            "prompt_hint": "分轮自然采集姓名/手机（进保险箱令牌化）及区域、工作类型、电动车、上岗时间等。",
        },
        {
            "node_key": "policy_qa_rag",
            "label": "城市政策答疑（强制带出处引用）",
            "enabled": True,
            "sort_order": 4,
            "branch_type": "normal",
            "trigger_action": "none",
            "minor_age_threshold": None,
            "prompt_hint": "严格基于当前城市生效版本政策知识库作答，必须附带政策出处，不得口头承诺录用。",
        },
        {
            "node_key": "station_recommend_and_book",
            "label": "就近站点推荐与到站面试预约",
            "enabled": True,
            "sort_order": 5,
            "branch_type": "booking",
            "trigger_action": "show_stations",
            "minor_age_threshold": None,
            "prompt_hint": "展示就近且有开放名额的站点列表，确认时段后触发 booking_confirmed。",
        },
        {
            "node_key": "human_handoff_escalation",
            "label": "疑难/投诉/强人工需求转接",
            "enabled": True,
            "sort_order": 6,
            "branch_type": "handoff",
            "trigger_action": "handoff",
            "minor_age_threshold": None,
            "prompt_hint": "遇到超纲政策、情绪激动或求职者明确要求人工时立即触发 handoff 并推送摘要。",
        },
    ],
}

DEFAULT_POLICY_KB_BY_CITY: dict[str, dict] = {
    "shanghai": {
        "city": "shanghai",
        "documents": [
            {
                "doc_id": "kb_sh_pay_v1",
                "city": "shanghai",
                "kb_version": "2026.10.1",
                "title": "上海区域骑手单价与雨季/高温补贴政策",
                "category": "compensation",
                "effective_date": "2026-10-01",
                "source_citation": "《上海配送运营部 2026Q4 薪酬与补贴细则 v2026.10.1》第 2.1–2.4 条",
                "content_markdown": "基础配送费按距离与时段阶梯结算；雨雪天气与 35℃ 以上高温时段按系统公告自动叠加补贴；最终薪酬以到站签约协议为准。",
                "active": True,
            },
            {
                "doc_id": "kb_sh_health_v1",
                "city": "shanghai",
                "kb_version": "2026.10.1",
                "title": "上海健康证办理与新骑手装备指引",
                "category": "onboarding",
                "effective_date": "2026-10-01",
                "source_citation": "《上海骑手入职合规手册 v2026.10.1》第 3.2 条",
                "content_markdown": "持有效食品类健康证可直接上岗；暂无健康证可先预约到站面试并在入职前于指定社区医院办理；合规国标电动车支持自带或站内租用。",
                "active": True,
            },
        ],
    },
    "beijing": {
        "city": "beijing",
        "documents": [
            {
                "doc_id": "kb_bj_pay_v1",
                "city": "beijing",
                "kb_version": "2026.10.1",
                "title": "北京区域骑手配送激励与冬季防寒补贴",
                "category": "compensation",
                "effective_date": "2026-10-01",
                "source_citation": "《北京运营中心 2026 冬季配送政策 v2026.10.1》第 1.3 条",
                "content_markdown": "全职与兼职骑手按完成单量与准时率核算；低温防寒补贴按气象预警时段发放；所有录用与定薪由站长面试确认。",
                "active": True,
            }
        ],
    },
    "hangzhou": {
        "city": "hangzhou",
        "documents": [
            {
                "doc_id": "kb_hz_onboard_v1",
                "city": "hangzhou",
                "kb_version": "2026.10.1",
                "title": "杭州区域电动车规范与健康证报销说明",
                "category": "onboarding",
                "effective_date": "2026-10-01",
                "source_citation": "《杭州骑手招聘政策汇编 v2026.10.1》第 4.1 条",
                "content_markdown": "入职满 30 天且出勤达标的新骑手凭正规票据申请健康证费用补贴；配送车辆须符合杭州新国标牌照要求。",
                "active": True,
            }
        ],
    },
    "shenzhen": {
        "city": "shenzhen",
        "documents": [
            {
                "doc_id": "kb_sz_pay_v1",
                "city": "shenzhen",
                "kb_version": "2026.10.1",
                "title": "深圳区域夜班与台风雨季配送政策",
                "category": "compensation",
                "effective_date": "2026-10-01",
                "source_citation": "《深圳配送业务管理规范 v2026.10.1》第 2.6 条",
                "content_markdown": "夜间 22:00–06:00 订单享受夜宵时段加价；台风橙色/红色预警期间严格遵循平台安全停运指令。",
                "active": True,
            }
        ],
    },
    "chengdu": {
        "city": "chengdu",
        "documents": [
            {
                "doc_id": "kb_cd_onboard_v1",
                "city": "chengdu",
                "kb_version": "2026.10.1",
                "title": "成都区域新人帮扶与灵活排班政策",
                "category": "onboarding",
                "effective_date": "2026-10-01",
                "source_citation": "《成都骑手成长计划 v2026.10.1》第 1.2 条",
                "content_markdown": "新入职骑手前 14 天配备老骑手带教与新手派单保护；支持全职固定班次与午晚高峰兼职班次。",
                "active": True,
            }
        ],
    },
}


async def seed_defaults_if_empty(session: AsyncSession) -> None:
    """Idempotently seed stations, staff RBAC accounts, initial published v1 configs, and Task 1 mock webhook."""
    now = utcnow()

    station_count = (await session.execute(select(func.count()).select_from(Station))).scalar_one()
    if station_count == 0:
        for st in DEFAULT_STATIONS:
            session.add(Station(**st))

    account_count = (await session.execute(select(func.count()).select_from(StaffAccount))).scalar_one()
    if account_count == 0:
        for acc in DEFAULT_STAFF_ACCOUNTS:
            session.add(
                StaffAccount(
                    user_id=acc["user_id"],
                    display_name=acc["display_name"],
                    role=acc["role"],
                    cities_json=json.dumps(acc["cities"], ensure_ascii=False),
                    stations_json=json.dumps(acc["stations"], ensure_ascii=False),
                    active=acc["active"],
                )
            )

    cfg_count = (await session.execute(select(func.count()).select_from(ConfigRevision))).scalar_one()
    if cfg_count == 0:
        seed_revisions = [
            ("collection_fields", "global", DEFAULT_COLLECTION_FIELDS, "初始化契约 v1 骑手 7 项核心采集字段（姓名/手机/出生年月禁止送大模型）"),
            ("dialog_flow", "global", DEFAULT_DIALOG_FLOW, "初始化对话流程节点（含未成年人 end_minor 终止分支与预约/转人工节点）"),
            ("stations_quotas", "global", {"stations": DEFAULT_STATIONS}, "初始化 5 城 10 站点开放名额与设计并发容量"),
            ("accounts_roles", "global", {"accounts": DEFAULT_STAFF_ACCOUNTS}, "初始化 5 类 RBAC 角色与演示账号"),
        ]
        for city_key, kb_payload in DEFAULT_POLICY_KB_BY_CITY.items():
            seed_revisions.append(
                ("policy_kb", city_key, kb_payload, f"初始化 {CITY_LABELS.get(city_key, city_key)} 政策知识库 v2026.10.1")
            )

        for domain, scope_key, payload, summary in seed_revisions:
            session.add(
                ConfigRevision(
                    domain=domain,
                    scope_key=scope_key,
                    version_number=1,
                    status="published",
                    payload_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    change_summary=summary,
                    author_id="admin_alice",
                    author_role="admin",
                    reviewer_id="ops_bob",
                    reviewer_role="ops",
                    review_comment="初始化基线版本复核通过",
                    created_at=now - datetime.timedelta(days=1),
                    submitted_at=now - datetime.timedelta(days=1),
                    reviewed_at=now - datetime.timedelta(days=1),
                    published_at=now - datetime.timedelta(days=1),
                )
            )

    sub_count = (await session.execute(select(func.count()).select_from(WebhookSubscription))).scalar_one()
    if sub_count == 0:
        session.add(
            WebhookSubscription(
                name="Task 1 Recruiting Agent Config Sync (Built-in Mock)",
                target_url="local://mock-task1/api/v1/agent/config-sync",
                events_json=json.dumps(["config.published", "config.rolled_back"], ensure_ascii=False),
                active=True,
            )
        )

    await session.commit()
