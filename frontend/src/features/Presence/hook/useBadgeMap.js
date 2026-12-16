import { useCallback, useEffect, useState } from "react";
import hrClient from "../../../api/hrClient";

// Employés actifs et leur situation du jour (événements RH)
export default function useBadgeMap() {
  const [badgeMap, setBadgeMap] = useState(null);
  const recharger = useCallback(
    () =>
      hrClient.get("employees/badge-map/")
        .then((r) => setBadgeMap(r.data))
        .catch(() => setBadgeMap(null)),
    []
  );
  useEffect(() => { recharger(); }, [recharger]);
  return { badgeMap, recharger };
}
