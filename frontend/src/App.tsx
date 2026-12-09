import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { useJobs } from "./store/jobs";
import { BatchPage } from "./pages/Batch";
import { CloningPage } from "./pages/Cloning";
import { DashboardPage } from "./pages/Dashboard";
import { EditorPage } from "./pages/Editor";
import { FineTunePage } from "./pages/FineTune";
import { HistoryPage } from "./pages/History";
import { ModelsPage } from "./pages/Models";
import { SettingsPage } from "./pages/Settings";
import { StudioPage } from "./pages/Studio";
import { VoicesPage } from "./pages/Voices";

export function App() {
  const connect = useJobs((s) => s.connect);
  useEffect(() => connect(), [connect]);
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<DashboardPage />} />
        <Route path="studio" element={<StudioPage />} />
        <Route path="cloning" element={<CloningPage />} />
        <Route path="voices" element={<VoicesPage />} />
        <Route path="batch" element={<BatchPage />} />
        <Route path="batch/:projectId" element={<BatchPage />} />
        <Route path="editor" element={<EditorPage />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="models" element={<ModelsPage />} />
        <Route path="finetune" element={<FineTunePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
