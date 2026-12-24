import { Menu, X } from "lucide-react";
import { useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";

import { useAuth } from "../context/useAuth";

const NAV_ITEMS = [
  { to: "/app", label: "Genie Chat" },
  { to: "/explore", label: "Explore" },
  { to: "/groups", label: "Groups" },
  { to: "/orders", label: "Orders" },
  { to: "/profile", label: "Profile" },
  { to: "/integrations", label: "MCP" },
];

export function Navbar() {
  const { token, user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleLogout = () => {
    logout();
    setMobileOpen(false);
    navigate("/login");
  };

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
        <Link
          to={token ? "/app" : "/"}
          className="flex items-center gap-2.5 font-semibold tracking-tight text-ink"
        >
          <span
            aria-hidden="true"
            className="flex h-8 w-8 items-center justify-center rounded-lg bg-coral text-sm font-bold text-white"
          >
            TG
          </span>
          <span>Twiggy Genie</span>
        </Link>

        {token ? (
          <>
            <nav aria-label="Primary" className="hidden items-center gap-1 md:flex">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-coral-soft text-coral"
                        : "text-muted hover:bg-cream hover:text-ink"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>

            <div className="hidden items-center gap-3 md:flex">
              {user && (
                <span className="rounded-full border border-leaf/25 bg-leaf-soft px-2.5 py-0.5 text-xs font-medium text-leaf">
                  {user.diet} · {user.city}
                </span>
              )}
              <button
                type="button"
                onClick={handleLogout}
                className="rounded-lg border border-line px-3 py-1.5 text-sm font-medium text-ink hover:bg-cream"
              >
                Sign out
              </button>
            </div>

            <button
              type="button"
              aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen((prev) => !prev)}
              className="rounded-lg border border-line p-2 text-ink md:hidden"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </>
        ) : (
          <div className="flex items-center gap-2">
            <Link
              to="/login"
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-ink hover:bg-cream"
            >
              Sign in
            </Link>
            <Link
              to="/register"
              className="rounded-lg bg-coral px-3.5 py-1.5 text-sm font-medium text-white hover:bg-coral-hover"
            >
              Get started
            </Link>
          </div>
        )}
      </div>

      {token && mobileOpen && (
        <nav
          aria-label="Mobile navigation"
          className="border-t border-line bg-surface px-4 py-3 md:hidden"
        >
          <div className="flex flex-col gap-1">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-2 text-sm font-medium ${
                    isActive
                      ? "bg-coral-soft text-coral"
                      : "text-ink hover:bg-cream"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
            <button
              type="button"
              onClick={handleLogout}
              className="mt-2 rounded-lg border border-line px-3 py-2 text-left text-sm font-medium text-ink hover:bg-cream"
            >
              Sign out
            </button>
          </div>
        </nav>
      )}
    </header>
  );
}
