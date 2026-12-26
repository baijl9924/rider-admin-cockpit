import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Progress,
  Row,
  Segmented,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  DownloadOutlined,
  FileExcelOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import type * as echarts from "echarts";

import {
  ApiError,
  type CockpitQueryParams,
  downloadWatermarkedExport,
  fetchCockpitOverview,
} from "../api";
import type {
  ChannelPerformanceRow,
  CockpitOverview,
  KnowledgeGapItem,
  StationQuotaRow,
} from "../types";
import { EChartBox } from "./EChartBox";

const { RangePicker } = DatePicker;
const { Text } = Typography;

interface CockpitDashboardProps {
  token: string;
  onExportCompleted: () => void;
}

const pct = (val: number) => `${(val * 100).toFixed(1)}%`;

export const CockpitDashboard: React.FC<CockpitDashboardProps> = ({ token, onExportCompleted }) => {
  const [overview, setOverview] = useState<CockpitOverview | null>(null);
  const [zeroPiiVerified, setZeroPiiVerified] = useState(false);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<"csv" | "xlsx" | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [channel, setChannel] = useState<string | undefined>(undefined);
  const [city, setCity] = useState<string | undefined>(undefined);
  const [stationId, setStationId] = useState<string | undefined>(undefined);
  const [dateRange, setDateRange] = useState<[Dayjs | null, Dayjs | null] | null>(null);
  const [granularity, setGranularity] = useState<"auto" | "day" | "hour">("auto");

  const queryParams = useMemo<CockpitQueryParams>(() => {
    return {
      channel,
      city,
      station_id: stationId,
      date_from: dateRange?.[0] ? dateRange[0].format("YYYY-MM-DD") : undefined,
      date_to: dateRange?.[1] ? dateRange[1].format("YYYY-MM-DD") : undefined,
      granularity,
    };
  }, [channel, city, stationId, dateRange, granularity]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchCockpitOverview(token, queryParams);
      setOverview(res.overview);
      setZeroPiiVerified(res.zeroPiiHeader === "true");
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMsg(`[${err.code}] ${err.message}`);
      } else {
        setErrorMsg("加载管理驾驶舱数据失败");
      }
    } finally {
      setLoading(false);
    }
  }, [token, queryParams]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleResetFilters = () => {
    setChannel(undefined);
    setCity(undefined);
    setStationId(undefined);
    setDateRange(null);
    setGranularity("auto");
  };

  const handleExport = async (fmt: "csv" | "xlsx") => {
    setExporting(fmt);
    try {
      const res = await downloadWatermarkedExport(token, {
        format: fmt,
        report_type: "full_cockpit",
        channel,
        city,
        station_id: stationId,
        date_from: queryParams.date_from,
        date_to: queryParams.date_to,
      });
      message.success(`已导出带水印报表 ${res.filename}（审计ID: ${res.auditId?.slice(0, 8)}）`);
      onExportCompleted();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(null);
    }
  };

  const filteredStations = useMemo(() => {
    const all = overview?.filter_options.stations ?? [];
    if (!city) return all;
    return all.filter((s) => s.city === city);
  }, [overview, city]);

  const funnelOption = useMemo<echarts.EChartsOption>(() => {
    const stages = overview?.funnel.stages ?? [];
    return {
      tooltip: {
        trigger: "item",
        formatter: (params: unknown) => {
          const p = params as { name: string; value: number; data?: { convPrev: string; convIn: string } };
          return `${p.name}<br/>人数：<b>${p.value}</b><br/>环节转化：${p.data?.convPrev ?? "-"}<br/>较进线：${p.data?.convIn ?? "-"}`;
        },
      },
      color: ["#165dff", "#2563eb", "#0284c7", "#0d9488", "#059669"],
      series: [
        {
          name: "招聘漏斗",
          type: "funnel",
          left: "8%",
          top: 12,
          bottom: 12,
          width: "84%",
          minSize: "28%",
          maxSize: "100%",
          sort: "none",
          gap: 4,
          itemStyle: { opacity: 0.96, borderColor: "#ffffff", borderWidth: 1 },
          label: {
            show: true,
            position: "inside",
            color: "#ffffff",
            fontSize: 13,
            fontWeight: 600,
            formatter: (params: unknown) => {
              const p = params as { name: string; value: number; data?: { convIn: string } };
              return `${p.name}  ${p.value} (${p.data?.convIn ?? ""})`;
            },
          },
          data: stages.map((s) => ({
            name: s.stage_label,
            value: s.count,
            convPrev: pct(s.conversion_from_prev),
            convIn: pct(s.conversion_from_inbound),
          })),
        },
      ],
    };
  }, [overview]);

  const concurrencyOption = useMemo<echarts.EChartsOption>(() => {
    const curve = overview?.concurrency;
    const pts = curve?.points ?? [];
    const cap = curve?.design_capacity ?? 120;
    const maxVal = Math.max(cap * 1.15, ...pts.map((p) => p.peak_sessions), 10);

    return {
      tooltip: { trigger: "axis" },
      legend: { data: ["峰值并发会话", "均值并发会话", "设计容量线"], top: 0 },
      grid: { left: 48, right: 24, top: 38, bottom: 38 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.bucket),
        axisLabel: { fontSize: 11 },
      },
      yAxis: {
        type: "value",
        name: "会话数",
        max: Math.ceil(maxVal),
      },
      series: [
        {
          name: "峰值并发会话",
          type: "line",
          smooth: true,
          symbolSize: 6,
          data: pts.map((p) => p.peak_sessions),
          lineStyle: { width: 2.5, color: "#165dff" },
          itemStyle: { color: "#165dff" },
          areaStyle: {
            color: "rgba(22, 93, 255, 0.12)",
          },
          markLine: {
            silent: true,
            symbol: "none",
            label: {
              formatter: `设计容量线: ${cap}`,
              position: "insideEndTop",
              color: "#d54941",
              fontWeight: 600,
            },
            lineStyle: { color: "#d54941", type: "dashed", width: 2 },
            data: [{ yAxis: cap }],
          },
        },
        {
          name: "均值并发会话",
          type: "line",
          smooth: true,
          symbolSize: 4,
          data: pts.map((p) => p.concurrent_sessions),
          lineStyle: { width: 1.8, color: "#00a870" },
          itemStyle: { color: "#00a870" },
        },
      ],
    };
  }, [overview]);

  const qaViolationOption = useMemo<echarts.EChartsOption>(() => {
    const items = overview?.qa_summary.violations_by_type ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 132, right: 24, top: 12, bottom: 26 },
      xAxis: { type: "value" },
      yAxis: {
        type: "category",
        data: items.map((i) => i.violation_label).reverse(),
        axisLabel: { fontSize: 12 },
      },
      series: [
        {
          name: "违规次数",
          type: "bar",
          barWidth: 18,
          data: items.map((i) => i.count).reverse(),
          itemStyle: { color: "#ed7b2f", borderRadius: [0, 4, 4, 0] },
        },
      ],
    };
  }, [overview]);

  const channelColumns: ColumnsType<ChannelPerformanceRow> = [
    { title: "渠道", dataIndex: "channel_label", key: "channel_label", fixed: "left", width: 130 },
    { title: "进线数", dataIndex: "inbound_leads", key: "inbound_leads", sorter: (a, b) => a.inbound_leads - b.inbound_leads, align: "right" },
    { title: "AI 接待率", dataIndex: "ai_reception_rate", key: "ai_reception_rate", render: pct, align: "right" },
    { title: "报名完整率", dataIndex: "signup_completion_rate", key: "signup_completion_rate", render: pct, align: "right" },
    {
      title: "AI 首响 (均值 / P95)",
      key: "latency",
      render: (_, r) => `${r.ai_first_response_ms_mean.toFixed(0)}ms / ${r.ai_first_response_ms_p95.toFixed(0)}ms`,
      align: "right",
    },
    { title: "预约到面率", dataIndex: "booking_to_interview_rate", key: "booking_to_interview_rate", render: pct, align: "right" },
    {
      title: "转人工率",
      dataIndex: "handoff_rate",
      key: "handoff_rate",
      render: (v: number) => <Tag color={v > 0.16 ? "orange" : "blue"}>{pct(v)}</Tag>,
      align: "right",
    },
    { title: "入职数", dataIndex: "hired_count", key: "hired_count", align: "right" },
    {
      title: "入职转化率",
      dataIndex: "hire_conversion_rate",
      key: "hire_conversion_rate",
      render: (v: number) => <Text strong style={{ color: "#00a870" }}>{pct(v)}</Text>,
      align: "right",
    },
  ];

  const stationColumns: ColumnsType<StationQuotaRow> = [
    { title: "站点名称", dataIndex: "station_name", key: "station_name", fixed: "left", width: 160 },
    { title: "城市", dataIndex: "city_label", key: "city_label", width: 78 },
    { title: "开放名额", dataIndex: "open_quota", key: "open_quota", align: "right" },
    { title: "预约人数", dataIndex: "booked_count", key: "booked_count", align: "right" },
    { title: "到面人数", dataIndex: "interviewed_count", key: "interviewed_count", align: "right" },
    { title: "已入职", dataIndex: "hired_count", key: "hired_count", align: "right" },
    {
      title: "名额缺口",
      dataIndex: "quota_gap",
      key: "quota_gap",
      align: "right",
      sorter: (a, b) => a.quota_gap - b.quota_gap,
      render: (gap: number) =>
        gap > 20 ? <Tag color="red">缺口 {gap}</Tag> : gap > 0 ? <Tag color="gold">缺口 {gap}</Tag> : <Tag color="green">已满额</Tag>,
    },
    {
      title: "名额达成率",
      dataIndex: "fill_rate",
      key: "fill_rate",
      width: 150,
      render: (v: number) => <Progress percent={Math.round(v * 100)} size="small" status={v >= 0.9 ? "success" : "active"} />,
    },
  ];

  const gapColumns: ColumnsType<KnowledgeGapItem> = [
    { title: "TOP", dataIndex: "rank", key: "rank", width: 64, render: (r: number) => <Tag color={r <= 3 ? "volcano" : "default"}>#{r}</Tag> },
    { title: "知识缺口主题", dataIndex: "topic", key: "topic", width: 160 },
    { title: "命中次数", dataIndex: "miss_count", key: "miss_count", align: "right", width: 96 },
    {
      title: "涉及城市",
      dataIndex: "affected_cities",
      key: "affected_cities",
      render: (cities: string[]) => (
        <Space size={4} wrap>
          {cities.map((c) => (
            <Tag key={c}>{c}</Tag>
          ))}
        </Space>
      ),
    },
    { title: "建议补充动作", dataIndex: "suggested_action", key: "suggested_action" },
  ];

  const kpis = overview?.kpis;

  return (
    <div>
      <Card className="filter-bar-card" styles={{ body: { padding: "14px 18px" } }}>
        <Space wrap size={[12, 10]} style={{ width: "100%", justifyContent: "space-between" }}>
          <Space wrap size={[10, 10]}>
            <Select
              allowClear
              placeholder="全部渠道"
              aria-label="按渠道筛选"
              style={{ width: 150 }}
              value={channel}
              onChange={(v) => setChannel(v)}
              options={overview?.filter_options.channels ?? []}
            />
            <Select
              allowClear
              placeholder="全部城市"
              aria-label="按城市筛选"
              style={{ width: 130 }}
              value={city}
              onChange={(v) => {
                setCity(v);
                setStationId(undefined);
              }}
              options={overview?.filter_options.cities ?? []}
            />
            <Select
              allowClear
              placeholder="全部站点"
              aria-label="按站点筛选"
              style={{ width: 190 }}
              value={stationId}
              onChange={(v) => setStationId(v)}
              options={filteredStations}
            />
            <RangePicker
              value={dateRange}
              onChange={(vals) => setDateRange(vals as [Dayjs | null, Dayjs | null] | null)}
              placeholder={["开始日期", "结束日期"]}
              presets={[
                {
                  label: "全量样本窗口",
                  value: [
                    overview?.filter_options.date_min ? dayjs(overview.filter_options.date_min) : dayjs().subtract(13, "day"),
                    overview?.filter_options.date_max ? dayjs(overview.filter_options.date_max) : dayjs(),
                  ],
                },
              ]}
            />
            <Segmented
              value={granularity}
              onChange={(val) => setGranularity(val as "auto" | "day" | "hour")}
              options={[
                { label: "自动粒度", value: "auto" },
                { label: "按日", value: "day" },
                { label: "按小时", value: "hour" },
              ]}
            />
            <Button onClick={handleResetFilters} icon={<ReloadOutlined />}>
              重置筛选
            </Button>
          </Space>

          <Space wrap>
            {zeroPiiVerified && (
              <Tag icon={<SafetyCertificateOutlined />} color="success">
                Zero-PII 接口校验通过
              </Tag>
            )}
            <Button
              icon={<DownloadOutlined />}
              loading={exporting === "csv"}
              onClick={() => void handleExport("csv")}
            >
              导出水印 CSV
            </Button>
            <Button
              type="primary"
              icon={<FileExcelOutlined />}
              loading={exporting === "xlsx"}
              onClick={() => void handleExport("xlsx")}
            >
              导出水印 Excel
            </Button>
          </Space>
        </Space>
      </Card>

      {errorMsg && (
        <Alert type="error" showIcon message={errorMsg} style={{ marginBottom: 16 }} />
      )}

      <Spin spinning={loading}>
        {/* 7 Core KPI Cards */}
        <Row gutter={[14, 14]} style={{ marginBottom: 18 }}>
          <Col xs={24} sm={12} md={8} xl={4}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">1. 进线线索数</div>
              <div className="kpi-value">{kpis?.inbound_leads.toLocaleString() ?? "--"}</div>
              <div className="kpi-sub">扫描事件 {kpis?.total_events_scanned.toLocaleString() ?? 0} 条</div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={3}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">2. AI 接待率</div>
              <div className="kpi-value" style={{ color: "#165dff" }}>{kpis ? pct(kpis.ai_reception_rate) : "--"}</div>
              <div className="kpi-sub">AI 接待 {kpis?.ai_received_leads.toLocaleString() ?? 0} 人</div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={3}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">3. 报名完整率</div>
              <div className="kpi-value">{kpis ? pct(kpis.signup_completion_rate) : "--"}</div>
              <div className="kpi-sub">完报 {kpis?.completed_leads.toLocaleString() ?? 0} 人</div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={4}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">4. AI 首响（均值 / P95）</div>
              <div className="kpi-value" style={{ fontSize: 22 }}>
                {kpis ? `${kpis.ai_first_response_ms_mean.toFixed(0)} / ${kpis.ai_first_response_ms_p95.toFixed(0)} ms` : "--"}
              </div>
              <div className="kpi-sub">SQL 精确一致 Nearest-Rank P95</div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={3}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">5. 预约到面率</div>
              <div className="kpi-value">{kpis ? pct(kpis.booking_to_interview_rate) : "--"}</div>
              <div className="kpi-sub">
                到面 {kpis?.interviewed_leads ?? 0} / 预约 {kpis?.booked_leads ?? 0}
              </div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={3}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">6. 转人工率</div>
              <div className="kpi-value" style={{ color: "#ed7b2f" }}>{kpis ? pct(kpis.handoff_rate) : "--"}</div>
              <div className="kpi-sub">转人工 {kpis?.handoff_leads ?? 0} 人</div>
            </Card>
          </Col>
          <Col xs={24} sm={12} md={8} xl={4}>
            <Card className="kpi-card" styles={{ body: { padding: "16px 18px" } }}>
              <div className="kpi-label">7. 入职人数 / 转化率</div>
              <div className="kpi-value" style={{ color: "#00a870" }}>
                {kpis ? `${kpis.hired_count.toLocaleString()} (${pct(kpis.hire_conversion_rate)})` : "--"}
              </div>
              <div className="kpi-sub">录用结果均由人工最终确认</div>
            </Card>
          </Col>
        </Row>

        {/* Row 2: Recruitment Funnel + Concurrency Curve vs Design Capacity */}
        <Row gutter={[16, 16]} style={{ marginBottom: 18 }}>
          <Col xs={24} lg={11}>
            <Card className="panel-card" title="一、招聘全链路漏斗（进线 → 完成报名 → 预约 → 到面 → 入职）">
              <EChartBox
                option={funnelOption}
                height={310}
                title="招聘漏斗转化图"
                caption="按当前渠道/城市/站点/日期筛选实时汇总，绝不暴露候选人个体明细。"
              />
            </Card>
          </Col>
          <Col xs={24} lg={13}>
            <Card
              className="panel-card"
              title="二、AI 会话并发曲线（对照设计容量线）"
              extra={
                overview && (
                  <Space size={8}>
                    <Tag color="blue">设计容量线：{overview.concurrency.design_capacity}</Tag>
                    <Tag color={overview.concurrency.over_capacity_buckets > 0 ? "red" : "green"}>
                      峰值利用率：{overview.concurrency.peak_utilization_pct.toFixed(1)}%
                    </Tag>
                  </Space>
                )
              }
            >
              <EChartBox
                option={concurrencyOption}
                height={310}
                title="会话并发曲线与设计容量对比"
                caption={`当前统计粒度：${overview?.concurrency.granularity === "hour" ? "小时桶" : "日峰值/均值桶"}；超容告警桶数：${overview?.concurrency.over_capacity_buckets ?? 0}。`}
              />
            </Card>
          </Col>
        </Row>

        {/* Row 3: Channel Performance Table */}
        <Card className="panel-card" title="三、渠道效果对比表" style={{ marginBottom: 18 }}>
          <div className="responsive-table-region" role="region" aria-label="渠道效果汇总表" tabIndex={0}>
            <Table
              rowKey="channel"
              size="middle"
              pagination={false}
              scroll={{ x: 960 }}
              dataSource={overview?.channels.rows ?? []}
              columns={channelColumns}
            />
          </div>
        </Card>

        {/* Row 4: Station Quota Gap Table */}
        <Card
          className="panel-card"
          title="四、站点招聘名额缺口表"
          style={{ marginBottom: 18 }}
          extra={
            overview && (
              <Space>
                <Tag color="geekblue">总开放名额：{overview.stations.total_open_quota}</Tag>
                <Tag color="green">已入职：{overview.stations.total_hired}</Tag>
                <Tag color="volcano">总缺口：{overview.stations.total_quota_gap}</Tag>
              </Space>
            )
          }
        >
          <div className="responsive-table-region" role="region" aria-label="站点名额缺口汇总表" tabIndex={0}>
            <Table
              rowKey="station_id"
              size="middle"
              pagination={{ pageSize: 10, hideOnSinglePage: true }}
              scroll={{ x: 920 }}
              dataSource={overview?.stations.rows ?? []}
              columns={stationColumns}
            />
          </div>
        </Card>

        {/* Row 5: AI QA Audit Summary */}
        <Card className="panel-card" title="五、AI 对话质检摘要与知识缺口 TOP">
          <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
            <Col xs={24} md={8}>
              <Card size="small" style={{ background: "#f8fafc" }}>
                <Statistic title="质检抽检会话数" value={overview?.qa_summary.sampled_count ?? 0} suffix="条" />
              </Card>
            </Col>
            <Col xs={24} md={8}>
              <Card size="small" style={{ background: "#fff7ed" }}>
                <Statistic
                  title="检出违规数"
                  value={overview?.qa_summary.violation_count ?? 0}
                  suffix="条"
                  prefix={<WarningOutlined style={{ color: "#ed7b2f" }} />}
                  valueStyle={{ color: "#c2410c" }}
                />
              </Card>
            </Col>
            <Col xs={24} md={8}>
              <Card size="small" style={{ background: "#f0fdf4" }}>
                <Statistic
                  title="质检违规率"
                  value={overview ? (overview.qa_summary.violation_rate * 100).toFixed(2) : "0.00"}
                  suffix="%"
                  valueStyle={{ color: (overview?.qa_summary.violation_rate ?? 0) > 0.1 ? "#d54941" : "#00a870" }}
                />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]}>
            <Col xs={24} lg={10}>
              <EChartBox
                option={qaViolationOption}
                height={260}
                title="AI 质检违规分类分布"
                caption="违规事件来源：任务 1 对话护栏与每日质检抽检。"
              />
            </Col>
            <Col xs={24} lg={14}>
              <div className="responsive-table-region" role="region" aria-label="AI 知识缺口 TOP 榜" tabIndex={0}>
                <Table
                  rowKey="topic"
                  size="small"
                  pagination={false}
                  scroll={{ x: 640 }}
                  dataSource={overview?.qa_summary.top_knowledge_gaps ?? []}
                  columns={gapColumns}
                />
              </div>
            </Col>
          </Row>
        </Card>
      </Spin>
    </div>
  );
};
