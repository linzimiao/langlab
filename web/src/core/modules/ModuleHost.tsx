import { Component, type ErrorInfo, type ReactNode } from "react";
import type { Capability } from "../types";
import { getModule } from "./registry";
import type { ModuleManifestItem } from "./types";

interface BoundaryProps {
  moduleId: string;
  children: ReactNode;
}

interface BoundaryState {
  message: string | null;
}

class ModuleErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { message: null };

  static getDerivedStateFromError(error: unknown): BoundaryState {
    return { message: error instanceof Error ? error.message : "未知渲染错误" };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    /* The fallback below is the user-visible recovery path. */
  }

  render() {
    if (this.state.message) {
      return (
        <div className="module-placeholder error" role="alert">
          <p className="eyebrow">MODULE ERROR</p>
          <h2>{this.props.moduleId} 模块渲染失败</h2>
          <p>{this.state.message}</p>
          <p className="hint">其他模块不受影响；刷新页面即可重试。</p>
        </div>
      );
    }
    return this.props.children;
  }
}

export interface ModuleHostProps {
  moduleId: string;
  capability?: Capability;
  manifest?: ModuleManifestItem;
}

export function ModuleHost({ moduleId, capability, manifest }: ModuleHostProps) {
  const module = getModule(moduleId);

  if (!module) {
    return (
      <div className="module-placeholder">
        <p className="eyebrow">MODULE NOT FOUND</p>
        <h2>未注册的模块</h2>
        <p>
          <code>{moduleId}</code> 不在前端注册表中。请检查模块清单或刷新页面。
        </p>
      </div>
    );
  }

  if (manifest && !manifest.enabled) {
    return (
      <div className="module-placeholder muted">
        <p className="eyebrow">MODULE DISABLED</p>
        <h2>{module.nav.label}模块已停用</h2>
        <p>
          后端模块清单将 <code>{module.id}</code> 标记为停用。可通过
          <code>LANGLAB_DISABLED_MODULES</code> 调整；其余模块继续工作。
        </p>
      </div>
    );
  }

  return (
    <div className="module-host" data-module={module.id}>
      {manifest?.degraded ? (
        <div className="module-degraded" role="status">
          <b>模块降级运行</b>
          <span>缺少依赖：{manifest.missing.join(", ") || "未知"}。页面仍可浏览，相关 API 可能不可用。</span>
        </div>
      ) : null}
      <ModuleErrorBoundary moduleId={module.id}>
        <module.Component module={module} capability={capability} />
      </ModuleErrorBoundary>
    </div>
  );
}
