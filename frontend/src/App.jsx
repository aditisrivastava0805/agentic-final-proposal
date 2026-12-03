import { Link, Route, Routes } from "react-router-dom";
import Card from "./components/Card.jsx";
import { EmptyState } from "./components/States.jsx";
import NewOuting from "./pages/NewOuting.jsx";
import OutingDetail from "./pages/OutingDetail.jsx";
import Start from "./pages/Start.jsx";

export default function App() {
  return (
    <>
      <header className="app-bar">
        <div className="app-bar-inner">
          <Link to="/" className="brand">Bill splitter</Link>
        </div>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<Start />} />
          <Route path="/outings/new" element={<NewOuting />} />
          <Route path="/outings/:id" element={<OutingDetail />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
    </>
  );
}

function NotFound() {
  return (
    <Card>
      <EmptyState emoji="🧭" text="This page doesn't exist.">
        <Link to="/" className="btn btn-primary">Go to your outings</Link>
      </EmptyState>
    </Card>
  );
}
