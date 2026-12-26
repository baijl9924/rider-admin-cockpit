import React, { useCallback, useEffect, useState } from "react";
import { Button, Card, Select, Space, Table, Tag, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { DownloadOutlined, FileExcelOutlined, ReloadOutlined } from "@ant-design/icons";

import { ApiError, downloadWatermarkedExport, fetchExportRecords } from "../api";
import type { ExportAuditRecord } from "../types";

interface ExportAuditCenterProps {
  token: string;
  refreshNonce: number;
}

export const ExportAuditCenter: React.FC<ExportAuditCenterProps> = ({ token, refreshNonce }) => {
  const [records, setRecords] = useState<ExportAuditRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [reportType, setReportType] = useState<"full_cockpit" | "kpis" | "channels" | "stations" | "concurrency" | "qa_summary">("full_cockpit");
  const [exporting, setExporting] = useState<"csv" | "xlsx" | null>(null);

  const loadRecords = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchExportRecords(token);
      setRecords(data);
    } catch (err) {
      message.error(err instanceof ApiError ? `[${err.code}] ${err.message}` : "加载导出审计记录失败");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadRecords();
  }, [loadRecords, refreshNonce]);

  const triggerExport = async (fmt: "csv" | "xlsx") => {
    setExporting(fmt);
    try {
      const res = await downloadWatermarkedExport(token, { format: fmt, report_type: reportType });
      message.success(`导出成功：${res.filename}（已写入审计记录）`);
      void loadRecords();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(null);
    }
  };

  const columns: ColumnsType<ExportAuditRecord> = [
    { title: "导出时间", dataIndex: "created_at", key: "created_at", width: 185 },
    {
      title: "格式",
      dataIndex: "export_format",
      key: "export_format",
      width: 85,
      render: (f: string) => <Tag color={f === "xlsx" ? "green" : "blue"}>{f.toUpperCase()}</Tag>,
    },
    { title: "报表类型", dataIndex: "report_type", key: "report_type", width: 130 },
    {
      title: "导出人 / 角色",
      key: "actor",
      width: 160,
      render: (_, r) => `${r.actor_id} (${r.actor_role})`,
    },
    { title: "行数", dataIndex: "row_count", key: "row_count", align: "right", width: 80 },
    { title: "大小 (Bytes)", dataIndex: "file_size_bytes", key: "file_size_bytes", align: "right", width: 110 },
    {
      title: "SHA-256 校验",
      dataIndex: "sha256_hex",
      key: "sha256_hex",
      width: 150,
      render: (h: string) => <code>{h.slice(0, 14)}…</code>,
    },
    { title: "内嵌水印内容", dataIndex: "watermark_text", key: "watermark_text", ellipsis: true },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card className="panel-card" title="生成带水印汇总报表（AC #6 · 零个人明文）">
        <Space wrap>
          <Select
            style={{ width: 220 }}
            value={reportType}
            onChange={(v) => setReportType(v)}
            options={[
              { value: "full_cockpit", label: "全量驾驶舱汇总工作簿" },
              { value: "kpis", label: "核心 7 指标摘要" },
              { value: "channels", label: "渠道效果对比报表" },
              { value: "stations", label: "站点名额缺口报表" },
              { value: "concurrency", label: "并发曲线与容量报表" },
              { value: "qa_summary", label: "AI 质检与知识缺口报表" },
            ]}
          />
          <Button icon={<DownloadOutlined />} loading={exporting === "csv"} onClick={() => void triggerExport("csv")}>
            导出水印 CSV
          </Button>
          <Button
            type="primary"
            icon={<FileExcelOutlined />}
            loading={exporting === "xlsx"}
            onClick={() => void triggerExport("xlsx")}
          >
            导出水印 Excel (.xlsx)
          </Button>
        </Space>
      </Card>

      <Card
        className="panel-card"
        title="不可篡改导出审计台账（Export Audit Ledger）"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void loadRecords()}>
            刷新记录
          </Button>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          size="middle"
          scroll={{ x: 980 }}
          pagination={{ pageSize: 10 }}
          dataSource={records}
          columns={columns}
        />
      </Card>
    </Space>
  );
};
