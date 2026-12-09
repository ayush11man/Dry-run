import { useEffect } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import Home from "./pages/Home.jsx";
import Setup from "./pages/Setup.jsx";
import Room from "./pages/Room.jsx";
import Report from "./pages/Report.jsx";
import History from "./pages/History.jsx";

function Shell({ children }) {
  return (
    <>
      <header className="topbar">
        <Link to="/" className="wordmark" aria-label="Dry Run, home">dry run<span className="dot">.</span></Link>
        <nav aria-label="Main">
          <NavLink to="/practice">Practise</NavLink>
          <NavLink to="/history">Your log</NavLink>
        </nav>
      </header>
      <main className="page" id="main">{children}</main>
      <footer className="footer">
        Dry Run is a final-year mini project from the Department of CSE, Sir MVIT, Bengaluru.
        Video stays in your browser; only the measurements and your answer audio reach the server.
      </footer>
    </>
  );
}

export default function App() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return (
    <Routes>
      <Route path="/interview/:id" element={<Room />} />
      <Route path="/" element={<Shell><Home /></Shell>} />
      <Route path="/practice" element={<Shell><Setup /></Shell>} />
      <Route path="/report/:id" element={<Shell><Report /></Shell>} />
      <Route path="/history" element={<Shell><History /></Shell>} />
      <Route path="*" element={<Shell><div className="empty-state"><h2>This page doesn't exist</h2>
        <p><Link to="/">Go to the home page</Link></p></div></Shell>} />
    </Routes>
  );
}
