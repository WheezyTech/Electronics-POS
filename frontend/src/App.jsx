
import {
  BrowserRouter,
  HashRouter,
  Routes,
  Route,
  Navigate,
} from "react-router-dom";
import { isInstalledApp } from "./utils/appEnvironment";

import { AuthProvider, useAuth } from "./context/AuthContext";
import ProtectedRoute from "./components/ProtectedRoute";
import DashboardLayout from "./layouts/DashboardLayout";

import Login from "./pages/auth/Login";
import PasswordReset from "./pages/auth/PasswordReset";
import VerifyEmail from "./pages/auth/VerifyEmail";
import Dashboard from "./pages/dashboard/Dashboard";
import Ledger from "./pages/finance/Ledger";
import POS from "./pages/sales/POS";
import Sales from "./pages/sales/Sales";
import ItemSalesHistory from "./pages/sales/ItemSalesHistory";
import Returns from "./pages/sales/Returns";
import Shifts from "./pages/sales/Shifts";
import Reports from "./pages/reports/Reports";
import Customers from "./pages/customers/Customers";
import Products from "./pages/products/Products";
import Inventory from "./pages/inventory/Inventory";
import Purchasing from "./pages/purchasing/Purchasing";
import Barcodes from "./pages/products/Barcodes";
import Settings from "./pages/settings/Settings";
import StoreSetup from "./pages/settings/StoreSetup";
import OfflineAccess from "./pages/settings/OfflineAccess";
import CashierPin from "./pages/settings/CashierPin";
import AppUpdates from "./pages/settings/AppUpdates";
import Gas from "./pages/gas/Gas";
import PublicLayout from "./layouts/PublicLayout";
import Home from "./pages/public/Home";
import About from "./pages/public/About";
import Services from "./pages/public/Services";
import Contact from "./pages/public/Contact";
import PublicReceipt from "./pages/public/PublicReceipt";
import Support from "./pages/support/Support";
import SecurityDashboard from "./pages/security/SecurityDashboard";
import Sessions from "./pages/security/Sessions";

// Electron exposes electronAPI through the preload script.
const Router = window.electronAPI ? HashRouter : BrowserRouter;

function getAuthenticatedLanding(user) {
  return ["ACCOUNTANT", "AUDITOR"].includes(user?.role)
    ? "/reports"
    : "/dashboard";
}

function AppEntry() {
  const { user, loading } = useAuth();

  if (!isInstalledApp()) return <Home />;
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        Loading account...
      </div>
    );
  }

  return (
    <Navigate
      to={user ? getAuthenticatedLanding(user) : "/login"}
      replace
    />
  );
}

function LoginEntry() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        Loading account...
      </div>
    );
  }

  return user
    ? <Navigate to={getAuthenticatedLanding(user)} replace />
    : <Login />;
}

function App() {
  return (
    <Router>
      <AuthProvider>
        <Routes>
          <Route element={<PublicLayout />}>
            <Route path="/" element={<AppEntry />} />
            <Route path="/about" element={<About />} />
            <Route path="/services" element={<Services />} />
            <Route path="/contact" element={<Contact />} />
            <Route path="/receipt/:token" element={<PublicReceipt />} />
          </Route>
          <Route path="/login" element={<LoginEntry />} />
          <Route path="/forgot-password" element={<PasswordReset />} />
          <Route path="/reset-password" element={<PasswordReset />} />
          <Route path="/verify-email" element={<VerifyEmail />} />

          <Route element={<ProtectedRoute />}>
            <Route element={<DashboardLayout />}>
              <Route path="/updates" element={<AppUpdates />} />
              <Route path="/sessions" element={<Sessions />} />
              <Route
                element={<ProtectedRoute allowedRoles={["ADMINISTRATOR"]} />}
              >
                <Route path="/security" element={<SecurityDashboard />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={["ADMINISTRATOR", "STORE_MANAGER", "ELECTRONICS_CASHIER", "GAS_LPG_CASHIER"]}
                  />
                }
              >
                <Route path="/ledger" element={<Ledger />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={["ADMINISTRATOR", "STORE_MANAGER", "CASHIER", "ELECTRONICS_CASHIER", "GAS_LPG_CASHIER", "SUPERVISOR"]}
                  />
                }
              >
                <Route path="/dashboard" element={<Dashboard />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute allowedRoles={["ADMINISTRATOR", "STORE_MANAGER"]} />
                }
              >
                <Route
                  path="/item-sales-history"
                  element={<ItemSalesHistory />}
                />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={["ADMINISTRATOR", "STORE_MANAGER", "CASHIER", "ELECTRONICS_CASHIER", "GAS_LPG_CASHIER", "SUPERVISOR"]}
                  />
                }
              >
                <Route path="/pos" element={<POS />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={["ADMINISTRATOR", "STORE_MANAGER", "CASHIER", "ELECTRONICS_CASHIER", "GAS_LPG_CASHIER", "SUPERVISOR"]}
                  />
                }
              >
                <Route path="/sales" element={<Sales />} />
                <Route path="/returns" element={<Returns />} />
                <Route path="/shifts" element={<Shifts />} />
                <Route path="/customers" element={<Customers />} />
                <Route path="/gas" element={<Gas />} />
                <Route
                  element={
                    <ProtectedRoute allowedRoles={["ADMINISTRATOR"]} />
                  }
                >
                  <Route path="/settings" element={<Settings />} />
                  <Route path="/configuration" element={<Settings />} />
                </Route>
                <Route
                  element={
                    <ProtectedRoute
                      allowedRoles={["ADMINISTRATOR", "STORE_MANAGER"]}
                    />
                  }
                >
                  <Route path="/store-setup" element={<StoreSetup />} />
                </Route>
                <Route
                  element={<ProtectedRoute allowedRoles={["CASHIER", "ELECTRONICS_CASHIER", "GAS_LPG_CASHIER", "SUPERVISOR"]} />}
                >
                  <Route path="/cashier-pin" element={<CashierPin />} />
                </Route>
                <Route
                  element={
                    <ProtectedRoute allowedRoles={["ADMINISTRATOR"]} />
                  }
                >
                  <Route path="/offline-access" element={<OfflineAccess />} />
                </Route>
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={["ADMINISTRATOR", "STORE_MANAGER"]}
                  />
                }
              >
                <Route path="/products" element={<Products />} />
                <Route path="/purchasing" element={<Purchasing />} />
                <Route path="/barcodes" element={<Barcodes />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={[
                      "ADMINISTRATOR",
                      "STORE_MANAGER",
                      "SUPERVISOR",
                    ]}
                  />
                }
              >
                <Route path="/inventory" element={<Inventory />} />
              </Route>
              <Route
                element={
                  <ProtectedRoute
                    allowedRoles={[
                      "ADMINISTRATOR",
                      "STORE_MANAGER",
                      "ACCOUNTANT",
                      "AUDITOR",
                    ]}
                  />
                }
              >
                <Route path="/reports" element={<Reports />} />
              </Route>
              <Route path="/support" element={<Support />} />
            </Route>
          </Route>

          <Route
            path="*"
            element={<Navigate to="/" replace />}
          />
        </Routes>
      </AuthProvider>
    </Router>
  );
}

export default App;
