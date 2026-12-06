import { useEffect, useState } from 'react';
import { api } from '../../api';
import { VARIABLE_CATALOG, type VariableMeta } from './variableCatalog';

export function useSourceVariableCatalog() {
  const [catalog, setCatalog] = useState<Record<string, VariableMeta>>(VARIABLE_CATALOG);
  useEffect(() => {
    let active = true;
    api<{ variables: { variable: string; label: string; unit: string }[] }>('/api/v1/sources/open_meteo/variables', { passive: true })
      .then(result => {
        if (!active) return;
        setCatalog(current => ({ ...current, ...Object.fromEntries(result.variables.map(item => [item.variable, { ...current[item.variable], label: item.label, shortLabel: current[item.variable]?.shortLabel || item.label, unit: item.unit || current[item.variable]?.unit || '', chart: current[item.variable]?.chart || 'line', group: current[item.variable]?.group || 'other' }])) }));
      }).catch(() => { /* The local catalog keeps stored variables readable offline. */ });
    return () => { active = false; };
  }, []);
  return catalog;
}

export function useSourceVariableLabels() {
  const catalog = useSourceVariableCatalog();
  return Object.fromEntries(Object.entries(catalog).map(([key, value]) => [key, value.label]));
}

