import { useCallback, useEffect, useState } from "react";
import type { Domain } from "./types";

const DOMAINS: Domain[] = ["listening", "speaking", "reading", "writing"];

function readRoute(): Domain {
  const candidate = window.location.hash.replace(/^#\/?/, "") as Domain;
  return DOMAINS.includes(candidate) ? candidate : "listening";
}

export function useHashRoute(): [Domain, (domain: Domain) => void] {
  const [route, setRoute] = useState<Domain>(readRoute);

  useEffect(() => {
    const onHashChange = () => setRoute(readRoute());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = useCallback((domain: Domain) => {
    window.location.hash = `/${domain}`;
    setRoute(domain);
  }, []);

  return [route, navigate];
}

export const DOMAIN_META: Record<Domain, { label: string; english: string; blurb: string }> = {
  listening: { label: "听力", english: "Listening", blurb: "三同步播放器 · 多粒度对齐" },
  speaking: { label: "口语", english: "Speaking", blurb: "跟读与发音反馈" },
  reading: { label: "阅读", english: "Reading", blurb: "逐字稿精读与理解" },
  writing: { label: "写作", english: "Writing", blurb: "复述任务与量规" },
};
