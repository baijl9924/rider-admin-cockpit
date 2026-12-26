import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Modal,
  Row,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  DiffOutlined,
  ReloadOutlined,
  RollbackOutlined,
  SendOutlined,
} from "@ant-design/icons";

import {
  ApiError,
  diffConfigVersions,
  fetchAllRevisions,
  fetchMockTask1Deliveries,
  fetchTask1Export,
  reviewRevision,
  rollbackConfig,
  submitRevision,
} from "../api";
import type {
  ConfigDiffResponse,
  ConfigRevision,
  MockTask1Delivery,
  Task1ConfigSyncPayload,
} from "../types";

const { Text } = Typography;

interface ReviewAndSyncCenterProps {
  token: string;
  currentUserId: string;
  currentRole: string;
  refreshNonce: number;
}

const STATUS_COLOR: Record<ConfigRevision["status"], string> = {
  draft: "default",
  pending_review: "processing",
  published: "success",
  rejected: "error",
  superseded: "warning",
};

export const ReviewAndSyncCenter: React.FC<ReviewAndSyncCenterProps> = ({
  token,
  currentUserId,
  currentRole,
  refreshNonce,
}) => {
  const [revisions, setRevisions] = useState<ConfigRevision[]>([]);
  const [task1Payload, setTask1Payload] = useState<Task1ConfigSyncPayload | null>(null);
  const [deliveries, setDeliveries] = useState<MockTask1Delivery[]>([]);
  const [loading, setLoading] = useState(false);

  const [diffModalOpen, setDiffModalOpen] = useState(false);
  const [diffResult, setDiffResult] = useState<ConfigDiffResponse | null>(null);

  const canReview = currentRole === "admin" || currentRole === "ops";

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [revs, t1, deliv] = await Promise.all([
        fetchAllRevisions(token),
        fetchTask1Export(token),
        fetchMockTask1Deliveries(token),
      ]);
      setRevisions(revs);
      setTask1Payload(t1);
      setDeliveries(deliv);
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "加载版本队列失败");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll, refreshNonce]);

  const handleSubmit = async (rev: ConfigRevision) => {
    try {
      await submitRevision(token, rev.id);
      message.success(`v${rev.version_number} 已提交第二人复核`);
      void loadAll();
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "提交失败");
    }
  };

  const handleReview = async (rev: ConfigRevision, decision: "approve" | "reject") => {
    try {
      await reviewRevision(
        token,
        rev.id,
        decision,
        decision === "approve" ? `由 ${currentUserId} 复核通过并发布生效` : `由 ${currentUserId} 退回修改`
      );
      message.success(
        decision === "approve"
          ? `已复核通过并发布 ${rev.domain} v${rev.version_number}，且已签名推送通知任务 1`
          : `已驳回 ${rev.domain} v${rev.version_number}`
      );
      void loadAll();
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "复核操作失败");
    }
  };

  const handleDiffAgainstPrev = async (rev: ConfigRevision) => {
    const baseVer = Math.max(1, rev.version_number - 1);
    try {
      const res = await diffConfigVersions(token, rev.domain, rev.scope_key, baseVer, rev.version_number);
      setDiffResult(res);
      setDiffModalOpen(true);
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "差异对比失败");
    }
  };

  const handleRollback = async (rev: ConfigRevision) => {
    try {
      const created = await rollbackConfig(
        token,
        rev.domain,
        rev.scope_key,
        rev.version_number,
        `管理员 ${currentUserId} 一键回滚至 v${rev.version_number}`
      );
      message.success(`已一键回滚至 v${rev.version_number}（生成新发布版本 v${created.version_number} 并同步任务 1）`);
      void loadAll();
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "回滚失败");
    }
  };

  const revColumns: ColumnsType<ConfigRevision> = [
    {
      title: "配置域 / 范围",
      key: "domain",
      width: 190,
      render: (_, r) => (
        <Space direction="vertical" size={2}>
          <Text strong>{r.domain}</Text>
          <Tag>{r.scope_key}</Tag>
        </Space>
      ),
    },
    {
      title: "版本",
      dataIndex: "version_number",
      key: "version_number",
      width: 90,
      render: (v: number, r) => (
        <Space direction="vertical" size={2}>
          <Tag color="geekblue">v{v}</Tag>
          {r.rollback_from_version && <Tag color="purple">回滚自 v{r.rollback_from_version}</Tag>}
        </Space>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      key: "status",
      width: 120,
      render: (st: ConfigRevision["status"]) => <Tag color={STATUS_COLOR[st]}>{st}</Tag>,
    },
    { title: "变更摘要", dataIndex: "change_summary", key: "change_summary" },
    {
      title: "起草人 / 复核人",
      key: "actors",
      width: 180,
      render: (_, r) => (
        <Space direction="vertical" size={2}>
          <Text style={{ fontSize: 12 }}>起草：{r.author_id}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            复核：{r.reviewer_id ?? "待第二人复核"}
          </Text>
        </Space>
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 300,
      render: (_, r) => {
        const isSelf = r.author_id === currentUserId;
        return (
          <Space wrap size={6}>
            {r.version_number > 1 && (
              <Button size="small" icon={<DiffOutlined />} onClick={() => void handleDiffAgainstPrev(r)}>
                对比 v{r.version_number - 1}
              </Button>
            )}
            {r.status === "draft" && canReview && (
              <Button size="small" type="primary" icon={<SendOutlined />} onClick={() => void handleSubmit(r)}>
                提审
              </Button>
            )}
            {r.status === "pending_review" && canReview && (
              <>
                <Button
                  size="small"
                  type="primary"
                  icon={<CheckCircleOutlined />}
                  onClick={() => void handleReview(r, "approve")}
                >
                  {isSelf ? "复核发布(禁止自批)" : "复核通过并发布"}
                </Button>
                <Button
                  size="small"
                  danger
                  icon={<CloseCircleOutlined />}
                  onClick={() => void handleReview(r, "reject")}
                >
                  驳回
                </Button>
              </>
            )}
            {r.status === "superseded" && canReview && (
              <Button size="small" icon={<RollbackOutlined />} onClick={() => void handleRollback(r)}>
                一键回滚至此版
              </Button>
            )}
          </Space>
        );
      },
    },
  ];

  const deliveryColumns: ColumnsType<MockTask1Delivery> = [
    { title: "事件类型", dataIndex: "event_type", key: "event_type", render: (v: string) => <Tag color="blue">{v}</Tag> },
    { title: "配置域", dataIndex: "config_domain", key: "config_domain" },
    { title: "生效版本", dataIndex: "version_number", key: "version_number", render: (v: number) => `v${v}` },
    {
      title: "HMAC-SHA256 验签",
      dataIndex: "signature_valid",
      key: "signature_valid",
      render: (ok: boolean) => (ok ? <Tag color="green">VERIFIED</Tag> : <Tag color="red">INVALID</Tag>),
    },
    {
      title: "禁止送大模型字段 (FORBID_LLM)",
      dataIndex: "forbidden_llm_fields",
      key: "forbidden_llm_fields",
      render: (fs: string[]) => (
        <Space wrap size={4}>
          {fs.map((f) => (
            <Tag key={f} color="red">
              {f}
            </Tag>
          ))}
        </Space>
      ),
    },
    { title: "接收时间", dataIndex: "received_at", key: "received_at" },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="双人复核演示提示：起草人提交配置后，若当前账号尝试自批将被后端强制拦截（HTTP 403 SELF_REVIEW_FORBIDDEN）；请通过右上角账号切换器切换为另一名 admin / ops 复核人完成审批发布。"
      />

      <Card
        className="panel-card"
        title="配置复核队列、版本历史与一键回滚"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void loadAll()}>
            刷新队列
          </Button>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          size="middle"
          scroll={{ x: 980 }}
          pagination={{ pageSize: 8 }}
          dataSource={revisions}
          columns={revColumns}
        />
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card className="panel-card" title="导出给任务 1 的契约配置 JSON（AC #5 禁止送模型校验）">
            {task1Payload && (
              <Space wrap style={{ marginBottom: 12 }}>
                <Text strong>禁止送大模型字段：</Text>
                {task1Payload.llm_guardrails.forbidden_llm_fields.map((f) => (
                  <Tag key={f} color="red">
                    FORBID_LLM: {f}
                  </Tag>
                ))}
              </Space>
            )}
            <pre className="code-preview">
              {task1Payload ? JSON.stringify(task1Payload, null, 2) : "加载中..."}
            </pre>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card className="panel-card" title="任务 1 Mock Webhook 同步回执（HMAC-SHA256 Outbox）">
            <Table
              rowKey="id"
              size="small"
              pagination={{ pageSize: 6 }}
              scroll={{ x: 640 }}
              dataSource={deliveries}
              columns={deliveryColumns}
              locale={{ emptyText: "发布或回滚配置后，签名同步通知会即时记录在此处" }}
            />
          </Card>
        </Col>
      </Row>

      <Modal
        title={
          diffResult
            ? `版本差异对比：${diffResult.domain}/${diffResult.scope_key} (v${diffResult.base_version} → v${diffResult.target_version})`
            : "版本差异"
        }
        open={diffModalOpen}
        onCancel={() => setDiffModalOpen(false)}
        footer={[
          <Button key="close" type="primary" onClick={() => setDiffModalOpen(false)}>
            关闭
          </Button>,
        ]}
        width={760}
      >
        {diffResult && (
          <div>
            <Space style={{ marginBottom: 12 }}>
              <Tag color="green">新增 {diffResult.added_count}</Tag>
              <Tag color="orange">修改 {diffResult.modified_count}</Tag>
              <Tag color="red">删除 {diffResult.removed_count}</Tag>
            </Space>
            {diffResult.changes.length === 0 ? (
              <Alert type="success" message="两个版本内容完全一致，无差异项。" />
            ) : (
              diffResult.changes.map((c, idx) => (
                <div key={`${c.path}-${idx}`} className={`diff-${c.change_type}`}>
                  <div>
                    <Tag color={c.change_type === "added" ? "green" : c.change_type === "removed" ? "red" : "orange"}>
                      {c.change_type.toUpperCase()}
                    </Tag>
                    <code>{c.path}</code>
                  </div>
                  <div style={{ marginTop: 4, fontSize: 12 }}>
                    {c.before !== undefined && (
                      <div>
                        <Text type="secondary">变更前：</Text>
                        <code>{JSON.stringify(c.before)}</code>
                      </div>
                    )}
                    {c.after !== undefined && (
                      <div>
                        <Text type="secondary">变更后：</Text>
                        <code>{JSON.stringify(c.after)}</code>
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </Modal>
    </Space>
  );
};
