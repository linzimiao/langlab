import { createRoot } from "react-dom/client";
import { AppShell } from "./app/AppShell";
import "./core/styles.css";

const root = document.getElementById("root");
if (!root) throw new Error("root element missing");
createRoot(root).render(<AppShell />);
