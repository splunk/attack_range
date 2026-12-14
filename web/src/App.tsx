import * as Tooltip from "@radix-ui/react-tooltip";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";

import { useAuth } from "@/auth/AuthContext";
import { AppShell } from "@/components/layout/AppShell";
import { ToastProvider } from "@/components/ui/Toaster";
import { AtomicsPage } from "@/pages/AtomicsPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { ImagesPage } from "@/pages/ImagesPage";
import { LoginPage } from "@/pages/LoginPage";
import { NewRangePage } from "@/pages/NewRangePage";
import { NewTemplatePage } from "@/pages/NewTemplatePage";
import { RangeDetailPage } from "@/pages/RangeDetailPage";
import { RangesPage } from "@/pages/RangesPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TemplateDetailPage } from "@/pages/TemplateDetailPage";
import { TemplatesPage } from "@/pages/TemplatesPage";

export function App() {
  return (
    <ToastProvider>
      <Tooltip.Provider delayDuration={250}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireAuth />}>
            <Route element={<AppShell />}>
              <Route index element={<DashboardPage />} />
              <Route path="ranges" element={<RangesPage />} />
              <Route path="ranges/new" element={<NewRangePage />} />
              <Route path="ranges/:rangeId" element={<RangeDetailPage />} />
              <Route path="templates" element={<TemplatesPage />} />
              <Route path="templates/new" element={<NewTemplatePage />} />
              <Route path="templates/*" element={<TemplateDetailPage />} />
              <Route path="images" element={<ImagesPage />} />
              <Route path="atomics" element={<AtomicsPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Tooltip.Provider>
    </ToastProvider>
  );
}

function RequireAuth() {
  const { apiKey } = useAuth();
  const location = useLocation();
  if (!apiKey) {
    return <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />;
  }
  return <Outlet />;
}
