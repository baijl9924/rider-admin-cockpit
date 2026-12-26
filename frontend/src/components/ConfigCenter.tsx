import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined, SaveOutlined, SendOutlined } from "@ant-design/icons";

import { ApiError, createConfigDraft, fetchPublishedConfig } from "../api";
import type {
  CollectionFieldItem,
  ConfigDomain,
  DialogFlowNodeItem,
  PolicyKBEntryItem,
  StaffAccount,
  StationQuotaConfigItem,
} from "../types";

const { Text } = Typography;

interface ConfigCenterProps {
  token: string;
  currentRole: string;
  onDraftCreated: () => void;
}

const CITY_OPTIONS = [
  { value: "shanghai", label: "上海 (shanghai)" },
  { value: "beijing", label: "北京 (beijing)" },
  { value: "hangzhou", label: "杭州 (hangzhou)" },
  { value: "shenzhen", label: "深圳 (shenzhen)" },
  { value: "chengdu", label: "成都 (chengdu)" },
];

export const ConfigCenter: React.FC<ConfigCenterProps> = ({ token, currentRole, onDraftCreated }) => {
  const [activeTab, setActiveTab] = useState<ConfigDomain>("collection_fields");
  const [loading, setLoading] = useState(false);

  const [fields, setFields] = useState<CollectionFieldItem[]>([]);
  const [fieldsVer, setFieldsVer] = useState(1);

  const [flowNodes, setFlowNodes] = useState<DialogFlowNodeItem[]>([]);
  const [minorAge, setMinorAge] = useState(18);
  const [minorEnabled, setMinorEnabled] = useState(true);
  const [flowVer, setFlowVer] = useState(1);

  const [kbCity, setKbCity] = useState("shanghai");
  const [kbDocs, setKbDocs] = useState<PolicyKBEntryItem[]>([]);
  const [kbVer, setKbVer] = useState(1);
  const [kbModalOpen, setKbModalOpen] = useState(false);
  const [kbForm] = Form.useForm();

  const [stations, setStations] = useState<StationQuotaConfigItem[]>([]);
  const [stationsVer, setStationsVer] = useState(1);

  const [accounts, setAccounts] = useState<StaffAccount[]>([]);
  const [accountsVer, setAccountsVer] = useState(1);

  const [summaryInput, setSummaryInput] = useState("");
  const [saving, setSaving] = useState(false);

  const canEdit = currentRole === "admin" || currentRole === "ops";

  const loadDomain = useCallback(
    async (domain: ConfigDomain, cityScope = kbCity) => {
      setLoading(true);
      try {
        const scope = domain === "policy_kb" ? cityScope : "global";
        const rev = await fetchPublishedConfig(token, domain, scope);
        if (domain === "collection_fields") {
          setFields((rev.payload.fields as CollectionFieldItem[]) || []);
          setFieldsVer(rev.version_number);
        } else if (domain === "dialog_flow") {
          setFlowNodes((rev.payload.nodes as DialogFlowNodeItem[]) || []);
          setMinorAge(Number(rev.payload.minor_age_threshold ?? 18));
          setMinorEnabled(Boolean(rev.payload.minor_termination_enabled ?? true));
          setFlowVer(rev.version_number);
        } else if (domain === "policy_kb") {
          setKbDocs((rev.payload.documents as PolicyKBEntryItem[]) || []);
          setKbVer(rev.version_number);
        } else if (domain === "stations_quotas") {
          setStations((rev.payload.stations as StationQuotaConfigItem[]) || []);
          setStationsVer(rev.version_number);
        } else if (domain === "accounts_roles") {
          setAccounts((rev.payload.accounts as StaffAccount[]) || []);
          setAccountsVer(rev.version_number);
        }
      } catch (err) {
        message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "加载配置失败");
      } finally {
        setLoading(false);
      }
    },
    [token, kbCity]
  );

  useEffect(() => {
    void loadDomain(activeTab, kbCity);
  }, [activeTab, kbCity, loadDomain]);

  const submitDraft = async (domain: ConfigDomain, scopeKey: string, payload: Record<string, unknown>, submitNow: boolean) => {
    const summary = summaryInput.trim() || `更新 ${domain} 配置草稿`;
    setSaving(true);
    try {
      const rev = await createConfigDraft(token, domain, {
        scope_key: scopeKey,
        payload,
        change_summary: summary,
        submit_immediately: submitNow,
      });
      message.success(
        submitNow
          ? `已创建 v${rev.version_number} 并提交第二人复核（请切换其他管理员/运营账号在「发布复核与版本」审批发布）`
          : `已保存草稿 v${rev.version_number}`
      );
      setSummaryInput("");
      onDraftCreated();
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "保存草稿失败");
    } finally {
      setSaving(false);
    }
  };

  const fieldColumns: ColumnsType<CollectionFieldItem> = [
    { title: "字段键", dataIndex: "field_key", key: "field_key", width: 130, render: (v: string) => <code>{v}</code> },
    { title: "字段名称", dataIndex: "label", key: "label", width: 180 },
    {
      title: "是否必填",
      dataIndex: "required",
      key: "required",
      render: (val: boolean, row) => (
        <Switch
          size="small"
          disabled={!canEdit}
          checked={val}
          onChange={(checked) =>
            setFields((prev) => prev.map((f) => (f.field_key === row.field_key ? { ...f, required: checked } : f)))
          }
        />
      ),
    },
    {
      title: "敏感分级",
      dataIndex: "sensitivity_level",
      key: "sensitivity_level",
      render: (val: "L1" | "L2" | "L3", row) => (
        <Select
          size="small"
          disabled={!canEdit}
          value={val}
          style={{ width: 108 }}
          onChange={(next) =>
            setFields((prev) => prev.map((f) => (f.field_key === row.field_key ? { ...f, sensitivity_level: next } : f)))
          }
          options={[
            { value: "L1", label: "L1 普通" },
            { value: "L2", label: "L2 敏感" },
            { value: "L3", label: "L3 高敏" },
          ]}
        />
      ),
    },
    {
      title: "大模型可见性（契约 AC#5）",
      dataIndex: "llm_visible",
      key: "llm_visible",
      render: (val: boolean, row) => (
        <Space>
          <Switch
            size="small"
            disabled={!canEdit}
            checked={val}
            onChange={(checked) =>
              setFields((prev) => prev.map((f) => (f.field_key === row.field_key ? { ...f, llm_visible: checked } : f)))
            }
          />
          {val ? <Tag color="green">允许送模型</Tag> : <Tag color="red">FORBID_LLM 禁止送模型</Tag>}
        </Space>
      ),
    },
    {
      title: "保留期（天）",
      dataIndex: "retention_days",
      key: "retention_days",
      render: (val: number, row) => (
        <InputNumber
          size="small"
          min={1}
          max={3650}
          disabled={!canEdit}
          value={val}
          onChange={(next) =>
            setFields((prev) =>
              prev.map((f) => (f.field_key === row.field_key ? { ...f, retention_days: Number(next ?? 90) } : f))
            )
          }
        />
      ),
    },
    {
      title: "掩码规则",
      dataIndex: "mask_rule",
      key: "mask_rule",
      render: (v: string) => <Tag>{v}</Tag>,
    },
  ];

  const flowColumns: ColumnsType<DialogFlowNodeItem> = [
    {
      title: "顺序",
      dataIndex: "sort_order",
      key: "sort_order",
      width: 84,
      render: (val: number, row) => (
        <InputNumber
          size="small"
          min={1}
          max={99}
          disabled={!canEdit}
          value={val}
          onChange={(next) =>
            setFlowNodes((prev) =>
              prev.map((n) => (n.node_key === row.node_key ? { ...n, sort_order: Number(next ?? 1) } : n))
            )
          }
        />
      ),
    },
    { title: "节点标识", dataIndex: "node_key", key: "node_key", render: (v: string) => <code>{v}</code> },
    { title: "节点名称", dataIndex: "label", key: "label" },
    {
      title: "分支类型 / 契约动作",
      key: "branch",
      render: (_, r) => (
        <Space>
          <Tag color={r.branch_type === "end_minor" ? "red" : r.branch_type === "handoff" ? "orange" : "blue"}>
            {r.branch_type}
          </Tag>
          <Tag color="geekblue">action: {r.trigger_action}</Tag>
        </Space>
      ),
    },
    {
      title: "启用开关",
      dataIndex: "enabled",
      key: "enabled",
      render: (val: boolean, row) => (
        <Switch
          size="small"
          disabled={!canEdit}
          checked={val}
          onChange={(checked) =>
            setFlowNodes((prev) => prev.map((n) => (n.node_key === row.node_key ? { ...n, enabled: checked } : n)))
          }
        />
      ),
    },
    { title: "流程指引", dataIndex: "prompt_hint", key: "prompt_hint" },
  ];

  const kbColumns: ColumnsType<PolicyKBEntryItem> = [
    { title: "文档 ID", dataIndex: "doc_id", key: "doc_id", width: 130, render: (v: string) => <code>{v}</code> },
    { title: "版本", dataIndex: "kb_version", key: "kb_version", width: 100, render: (v: string) => <Tag color="blue">{v}</Tag> },
    { title: "标题", dataIndex: "title", key: "title", width: 220 },
    { title: "强制引用出处", dataIndex: "source_citation", key: "source_citation", width: 240 },
    { title: "生效日期", dataIndex: "effective_date", key: "effective_date", width: 110 },
    { title: "政策正文摘要", dataIndex: "content_markdown", key: "content_markdown", ellipsis: true },
  ];

  const stationCfgColumns: ColumnsType<StationQuotaConfigItem> = [
    { title: "站点 ID", dataIndex: "id", key: "id", render: (v: string) => <code>{v}</code> },
    { title: "站点名称", dataIndex: "name", key: "name" },
    { title: "城市", dataIndex: "city", key: "city" },
    { title: "坐标 (lat, lng)", key: "coords", render: (_, r) => `${r.lat.toFixed(4)}, ${r.lng.toFixed(4)}` },
    {
      title: "开放名额 (open_quota)",
      dataIndex: "open_quota",
      key: "open_quota",
      render: (val: number, row) => (
        <InputNumber
          size="small"
          min={0}
          max={10000}
          disabled={!canEdit}
          value={val}
          onChange={(next) =>
            setStations((prev) => prev.map((s) => (s.id === row.id ? { ...s, open_quota: Number(next ?? 0) } : s)))
          }
        />
      ),
    },
    {
      title: "设计并发容量",
      dataIndex: "design_capacity",
      key: "design_capacity",
      render: (val: number, row) => (
        <InputNumber
          size="small"
          min={1}
          max={1000}
          disabled={!canEdit}
          value={val}
          onChange={(next) =>
            setStations((prev) => prev.map((s) => (s.id === row.id ? { ...s, design_capacity: Number(next ?? 10) } : s)))
          }
        />
      ),
    },
  ];

  const accountColumns: ColumnsType<StaffAccount> = [
    { title: "账号 ID", dataIndex: "user_id", key: "user_id", render: (v: string) => <code>{v}</code> },
    { title: "展示名称", dataIndex: "display_name", key: "display_name" },
    {
      title: "RBAC 角色（对齐任务 5）",
      dataIndex: "role",
      key: "role",
      render: (val: StaffAccount["role"], row) => (
        <Select
          size="small"
          disabled={!canEdit}
          value={val}
          style={{ width: 145 }}
          onChange={(next) =>
            setAccounts((prev) => prev.map((a) => (a.user_id === row.user_id ? { ...a, role: next } : a)))
          }
          options={[
            { value: "admin", label: "admin (管理员)" },
            { value: "ops", label: "ops (运营)" },
            { value: "station_manager", label: "station_manager" },
            { value: "recruiter", label: "recruiter (招聘)" },
            { value: "auditor", label: "auditor (审计)" },
          ]}
        />
      ),
    },
    {
      title: "城市范围",
      dataIndex: "cities",
      key: "cities",
      render: (cs: string[]) => cs.map((c) => <Tag key={c}>{c}</Tag>),
    },
    {
      title: "站点范围",
      dataIndex: "stations",
      key: "stations",
      render: (ss: string[]) => ss.map((s) => <Tag key={s}>{s}</Tag>),
    },
    {
      title: "启用",
      dataIndex: "active",
      key: "active",
      render: (val: boolean, row) => (
        <Switch
          size="small"
          disabled={!canEdit}
          checked={val}
          onChange={(checked) =>
            setAccounts((prev) => prev.map((a) => (a.user_id === row.user_id ? { ...a, active: checked } : a)))
          }
        />
      ),
    },
  ];

  const renderDraftToolbar = (domain: ConfigDomain, scopeKey: string, payload: Record<string, unknown>, curVer: number) => (
    <Space wrap style={{ width: "100%", justifyContent: "space-between", marginBottom: 14 }}>
      <Space>
        <Tag color="green">当前生效版本：v{curVer}</Tag>
        <Text type="secondary">所有配置修改均须经「第二人复核」后方可发布并同步至任务 1</Text>
      </Space>
      {canEdit && (
        <Space wrap>
          <Input
            placeholder="填写本次变更说明（用于复核与版本审计）"
            style={{ width: 280 }}
            value={summaryInput}
            onChange={(e) => setSummaryInput(e.target.value)}
          />
          <Button
            icon={<SaveOutlined />}
            loading={saving}
            onClick={() => void submitDraft(domain, scopeKey, payload, false)}
          >
            保存草稿
          </Button>
          <Button
            type="primary"
            icon={<SendOutlined />}
            loading={saving}
            onClick={() => void submitDraft(domain, scopeKey, payload, true)}
          >
            提交第二人复核
          </Button>
        </Space>
      )}
    </Space>
  );

  const handleAddPolicyDoc = async () => {
    const vals = await kbForm.validateFields();
    const nextDoc: PolicyKBEntryItem = {
      doc_id: `kb_${kbCity}_${Date.now().toString(36)}`,
      city: kbCity,
      kb_version: vals.kb_version,
      title: vals.title,
      category: vals.category,
      effective_date: vals.effective_date,
      source_citation: vals.source_citation,
      content_markdown: vals.content_markdown,
      active: true,
    };
    setKbDocs((prev) => [...prev, nextDoc]);
    setKbModalOpen(false);
    kbForm.resetFields();
    message.info("已加入当前城市知识库编辑列表，请点击「提交第二人复核」生效");
  };

  return (
    <Card className="panel-card" title="配置中心（全 5 大业务域 · 严格双人复核发布）">
      {!canEdit && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 14 }}
          message={`当前角色为 ${currentRole}（只读模式）。如需编辑并提交配置草稿，请切换为 admin 或 ops 账号。`}
        />
      )}

      <Tabs
        activeKey={activeTab}
        onChange={(k) => setActiveTab(k as ConfigDomain)}
        items={[
          {
            key: "collection_fields",
            label: "1. 采集字段与脱敏级别",
            children: (
              <div>
                {renderDraftToolbar("collection_fields", "global", { fields }, fieldsVer)}
                <Table
                  rowKey="field_key"
                  loading={loading}
                  size="middle"
                  pagination={false}
                  scroll={{ x: 960 }}
                  dataSource={fields}
                  columns={fieldColumns}
                />
              </div>
            ),
          },
          {
            key: "dialog_flow",
            label: "2. 对话流程节点与未成年分支",
            children: (
              <div>
                {renderDraftToolbar(
                  "dialog_flow",
                  "global",
                  {
                    minor_age_threshold: minorAge,
                    minor_termination_enabled: minorEnabled,
                    nodes: flowNodes,
                  },
                  flowVer
                )}
                <Space style={{ marginBottom: 14 }}>
                  <Text strong>未成年终止阈值（周岁）：</Text>
                  <InputNumber
                    min={16}
                    max={21}
                    disabled={!canEdit}
                    value={minorAge}
                    onChange={(v) => setMinorAge(Number(v ?? 18))}
                  />
                  <Text strong>启用 end_minor 硬终止分支：</Text>
                  <Switch disabled={!canEdit} checked={minorEnabled} onChange={setMinorEnabled} />
                </Space>
                <Table
                  rowKey="node_key"
                  loading={loading}
                  size="middle"
                  pagination={false}
                  scroll={{ x: 920 }}
                  dataSource={[...flowNodes].sort((a, b) => a.sort_order - b.sort_order)}
                  columns={flowColumns}
                />
              </div>
            ),
          },
          {
            key: "policy_kb",
            label: "3. 政策知识库（按城市/版本）",
            children: (
              <div>
                <Space style={{ marginBottom: 14 }} wrap>
                  <Text strong>选择城市：</Text>
                  <Select
                    style={{ width: 180 }}
                    value={kbCity}
                    onChange={(v) => setKbCity(v)}
                    options={CITY_OPTIONS}
                  />
                  {canEdit && (
                    <Button icon={<PlusOutlined />} onClick={() => setKbModalOpen(true)}>
                      新增城市政策文档
                    </Button>
                  )}
                </Space>
                {renderDraftToolbar("policy_kb", kbCity, { city: kbCity, documents: kbDocs }, kbVer)}
                <Table
                  rowKey="doc_id"
                  loading={loading}
                  size="middle"
                  pagination={false}
                  scroll={{ x: 920 }}
                  dataSource={kbDocs}
                  columns={kbColumns}
                />
              </div>
            ),
          },
          {
            key: "stations_quotas",
            label: "4. 站点与名额配置",
            children: (
              <div>
                {renderDraftToolbar("stations_quotas", "global", { stations }, stationsVer)}
                <Table
                  rowKey="id"
                  loading={loading}
                  size="middle"
                  pagination={false}
                  scroll={{ x: 900 }}
                  dataSource={stations}
                  columns={stationCfgColumns}
                />
              </div>
            ),
          },
          {
            key: "accounts_roles",
            label: "5. 账号与角色（RBAC）",
            children: (
              <div>
                {renderDraftToolbar("accounts_roles", "global", { accounts }, accountsVer)}
                <Table
                  rowKey="user_id"
                  loading={loading}
                  size="middle"
                  pagination={false}
                  scroll={{ x: 860 }}
                  dataSource={accounts}
                  columns={accountColumns}
                />
              </div>
            ),
          },
        ]}
      />

      <Modal
        title={`新增 ${kbCity} 政策知识库条目`}
        open={kbModalOpen}
        onCancel={() => setKbModalOpen(false)}
        onOk={() => void handleAddPolicyDoc()}
        okText="加入草稿列表"
      >
        <Form form={kbForm} layout="vertical" initialValues={{ category: "compensation", effective_date: "2026-12-26", kb_version: "2026.12.1" }}>
          <Form.Item name="kb_version" label="政策版本号" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="title" label="文档标题" rules={[{ required: true }]}>
            <Input placeholder="例如：上海 2026 冬季防寒与雨雪补贴政策" />
          </Form.Item>
          <Form.Item name="category" label="分类" rules={[{ required: true }]}>
            <Select options={[{ value: "compensation", label: "薪酬补贴" }, { value: "onboarding", label: "入职合规" }, { value: "safety", label: "安全规范" }]} />
          </Form.Item>
          <Form.Item name="effective_date" label="生效日期 (YYYY-MM-DD)" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="source_citation" label="权威出处（AI 回答强制引用）" rules={[{ required: true }]}>
            <Input placeholder="例如：《上海运营中心 2026Q4 补贴细则》第 3.1 条" />
          </Form.Item>
          <Form.Item name="content_markdown" label="政策正文" rules={[{ required: true }]}>
            <Input.TextArea rows={4} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
};
