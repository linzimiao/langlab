import { useCallback, useEffect, useState } from "react";
import { getModule, getModules } from "./modules/registry";
import type { ModuleId } from "./modules/types";

function readRoute(): ModuleId {
  const candidate = window.location.hash.replace(/^#\/?/, "");
  if (getModule(candidate)) return candidate as ModuleId;
  return getModules()[0]?.id ?? "listening";
}

export function useModuleRoute(): [ModuleId, (moduleId: ModuleId) => void] {
  const [route, setRoute] = useState<ModuleId>(readRoute);

  useEffect(() => {
    const onHashChange = () => setRoute(readRoute());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = useCallback((moduleId: ModuleId) => {
    window.location.hash = `/${moduleId}`;
    setRoute(moduleId);
  }, []);

  return [route, navigate];
}
