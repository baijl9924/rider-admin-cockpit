import React, { useEffect, useState } from "react";
import { Layout, Menu, Select, Space, Spin, Tag, Typography, message } from "antd";
import {
  AuditOutlined,
  DashboardOutlined,
  FileProtectOutlined,
  SafetyOutlined,
  SettingOutlined,
  UserSwitchOutlined,
} from "@ant-design/icons";

import { fetchDemoAccounts, loginStaff } from "./api";
import { CockpitDashboard } from "./components/CockpitDashboard";
import { ConfigCenter } from "./components/ConfigCenter";
import { ExportAuditCenter } from "./components/ExportAuditCenter";
import { ReviewAndSyncCenter } from "./components/ReviewAndSyncCenter";
import type { StaffAccount, StaffTokenResponse } from "./types";

const { Sider, Header, Content } = Layout;
const { Text } = Typography;

type NavKey = "cockpit" | "config" | "reviews" | "exports";

const PAGE_TITLES: Record<NavKey, string> = {
  cockpit: "管理驾驶舱 · 实时汇总分析",
  config: "配置后台 · 规则与知识库管理",
  reviews: "双人复核发布 · 版本差异与任务 1 同步",
  exports: "水印报表导出 · 审计台账",
};

export const App: React.FC = () => {
  const [nav, setNav] = useState<NavKey>("cockpit");
  const [accounts, setAccounts] = useState<StaffAccount[]>([]);
  const [session, setSession] = useState<StaffTokenResponse | null>(null);
  const [booting, setBooting] = useState(true);
  const [refreshNonce, setRefreshNonce] = useState(0);

  const switchAccount = async (userId: string) => {
    try {
      const tok = await loginStaff(userId);
      setSession(tok);
      message.info(`已切换登录身份：${tok.display_name} (${tok.role})`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "切换账号失败");
    }
  };

  useEffect(() => {
    document.title = `${PAGE_TITLES[nav]} | 骑手招聘 Agent 管理平台`;
  }, [nav]);

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const list = await fetchDemoAccounts();
        if (!mounted) return;
        setAccounts(list);
        const defaultUser = list.find((a) => a.user_id === "admin_alice")?.user_id || list[0]?.user_id || "admin_alice";
        const tok = await loginStaff(defaultUser);
        if (!mounted) return;
        setSession(tok);
      } catch (err) {
        message.error(err instanceof Error ? err.message : "初始化认证失败");
      } finally {
        if (mounted) setBooting(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  if (booting || !session) {
    return (
      <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <Spin size="large" tip="正在加载管理驾驶舱与契约认证..." />
      </div>
    );
  }

  return (
    <Layout className="cockpit-shell">
      <a href="#main-content" className="skip-link visually-hidden">
        跳转到主内容区
      </a>

      <Sider width={236} className="cockpit-sider" breakpoint="lg" collapsedWidth={64}>
        <div className="brand-header">
          <span className="brand-badge" aria-hidden="true">
            骑
          </span>
          <div>
            <div className="brand-title">骑手招聘驾驶舱</div>
            <div className="brand-subtitle">Task 4/5 · Contract v1</div>
          </div>
        </div>
        <nav aria-label="主导航">
          <Menu
            theme="dark"
            mode="inline"
            selectedKeys={[nav]}
            onClick={(e) => setNav(e.key as NavKey)}
            style={{ background: "transparent", marginTop: 8 }}
            items={[
              { key: "cockpit", icon: <DashboardOutlined />, label: "管理驾驶舱" },
              { key: "config", icon: <SettingOutlined />, label: "配置后台" },
              { key: "reviews", icon: <AuditOutlined />, label: "复核与版本同步" },
              { key: "exports", icon: <FileProtectOutlined />, label: "水印导出审计" },
            ]}
          />
        </nav>
      </Sider>

      <Layout>
        <Header className="cockpit-topbar">
          <Space align="center" size={12}>
            <h1 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: "#141c2c" }}>{PAGE_TITLES[nav]}</h1>
            <Tag icon={<SafetyOutlined />} color="green">
              仅出汇总 · 零个人明文
            </Tag>
          </Space>

          <Space align="center" size={10}>
            <UserSwitchOutlined style={{ color: "#526077" }} />
            <Text type="secondary" style={{ fontSize: 13 }}>
              当前身份：
            </Text>
            <Select
              aria-label="切换演示员工身份"
              style={{ width: 230 }}
              value={session.user_id}
              onChange={(uid) => void switchAccount(uid)}
              options={accounts.map((a) => ({
                value: a.user_id,
                label: `${a.display_name} [${a.role}]`,
              }))}
            />
          </Space>
        </Header>

        <Content>
          <main id="main-content" tabIndex={-1} className="cockpit-main">
            {nav === "cockpit" && (
              <CockpitDashboard
                token={session.access_token}
                onExportCompleted={() => setRefreshNonce((n) => n + 1)}
              />
            )}
            {nav === "config" && (
              <ConfigCenter
                token={session.access_token}
                currentRole={session.role}
                onDraftCreated={() => setRefreshNonce((n) => n + 1)}
              />
            )}
            {nav === "reviews" && (
              <ReviewAndSyncCenter
                token={session.access_token}
                currentUserId={session.user_id}
                currentRole={session.role}
                refreshNonce={refreshNonce}
              />
            )}
            {nav === "exports" && (
              <ExportAuditCenter token={session.access_token} refreshNonce={refreshNonce} />
            )}
          </main>
        </Content>
      </Layout>
    </Layout>
  );
};

export default App;
