import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { SectorCompareLayout } from '../components/sector/SectorCompareLayout';
import type { SectorConfig } from '../components/sector/sectorConfig';

const config: SectorConfig = {
  key: 'agriculture',
  label: 'Agriculture',
  accent: '#72B852',
  accentToken: '#72B852',
  accentRGB: '114,184,82',
  Header: () => <div />,
  entityKey: 'companies',
  profilePath: (id) => `/agriculture/${id}`,
  endpoints: { lobbying: '', contracts: '', enforcement: '' },
};

const entities = [
  { id: 'a', name: 'AGCO Corporation', ticker: 'AGCO' },
  { id: 'b', name: 'American Vanguard', ticker: 'AVD' },
  { id: 'c', name: 'Cargill', ticker: null },
];

describe('SectorCompareLayout mobile selectors', () => {
  it('keeps both selected company names accessible and exposes a full-width mobile flow', () => {
    const changeA = vi.fn();
    const { container } = render(
      <SectorCompareLayout
        config={config}
        title="Agriculture comparison"
        subtitle="Compare agriculture companies."
        entities={entities}
        compared={[]}
        entityToDisplay={(entity) => entity}
        comparedToDisplay={(entity) => entity}
        metricGroups={[]}
        idA="a"
        idB="b"
        onChangeA={changeA}
        onChangeB={vi.fn()}
        onCompare={vi.fn()}
        loading={false}
        comparing={false}
        labelA="Company A"
        labelB="Company B"
      />,
    );

    const companyA = screen.getByRole('button', { name: 'Company A: AGCO Corporation' });
    expect(screen.getByRole('button', { name: 'Company B: American Vanguard' })).toBeTruthy();
    expect(container.querySelector('.sector-compare-selector')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Compare' }).className).toContain('sector-compare-submit');

    fireEvent.click(companyA);
    expect(screen.getByRole('listbox', { name: 'Company A options' })).toBeTruthy();
    expect(screen.getByRole('textbox', { name: 'Search Company A' })).toBeTruthy();
    fireEvent.click(screen.getByRole('option', { name: /Cargill/ }));
    expect(changeA).toHaveBeenCalledWith('c');

    expect([...container.querySelectorAll('style')].some((style) => style.textContent?.includes('@media (max-width: 640px)') && style.textContent.includes('grid-template-columns: minmax(0, 1fr)'))).toBe(true);
  });
});
