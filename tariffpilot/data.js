/* FICTIONAL demo data: "Northbeam Pantry Imports Ltd." and every supplier below are invented.
 * Prices and duty rates are illustrative for the demo, not official tariff rates
 * (check the CBSA Customs Tariff or a licensed customs broker before you rely on a number).
 * FX fallback = Bank of Canada daily rates for 2026-12-14 (public data); live rates are fetched in the browser.
 */
(function (root) {
  'use strict';
  const FX_FALLBACK = { date: '2026-12-14', rates: { USD: 1.4428, EUR: 1.5506, INR: 0.01565, TRY: 0.0282, CNY: 0.2155, CAD: 1 } };
  const COMPANY = { name: 'Northbeam Pantry Imports Ltd.', city: 'Burnaby, BC', note: 'Fictional specialty-food importer and 3-store retailer', skus: 13 };

  // offer helper
  const o = (id, supplier, origin, currency, unitCost, extra) => Object.assign({ id, supplier, origin, currency, unitCost,
    dutyRate: 0, freightPerKg: 0.9, brokeragePerOrder: 85, unitsPerOrder: 1500, minOrderUnits: 500, leadDays: 10, routeRisk: 'low', treatment: origin === 'US' ? 'CUSMA (0%)' : 'MFN' }, extra || {});

  const PRODUCTS = [
    { sku: 'PIS-400', name: 'Roasted pistachios 400 g', category: 'Nuts', hs: '0802.51', kgPerUnit: 0.42, shelfPrice: 12.99, unitsPerYear: 9000, currentOffer: 'PIS-US',
      offers: [o('PIS-US', 'Sierra Orchard Nuts', 'US', 'USD', 5.1, { freightPerKg: 0.35 }),
               o('PIS-TR', 'Antep Valley Foods', 'TR', 'USD', 4.55, { freightPerKg: 1.8, leadDays: 35, routeRisk: 'medium', unitsPerOrder: 3000, minOrderUnits: 2400 })] },
    { sku: 'ALM-500', name: 'Almonds 500 g', category: 'Nuts', hs: '0802.12', kgPerUnit: 0.52, shelfPrice: 10.99, unitsPerYear: 7000, currentOffer: 'ALM-US',
      offers: [o('ALM-US', 'Valley Crest Almonds', 'US', 'USD', 4.35, { freightPerKg: 0.35 }),
               o('ALM-ES', 'Levante Almendras', 'ES', 'EUR', 3.95, { freightPerKg: 1.5, leadDays: 28, unitsPerOrder: 2500 })] },
    { sku: 'RIC-4K5', name: 'Basmati rice 4.5 kg', category: 'Grains', hs: '1006.30', kgPerUnit: 4.55, shelfPrice: 17.99, unitsPerYear: 12000, currentOffer: 'RIC-IN',
      offers: [o('RIC-IN', 'Punjab Grain Exports', 'IN', 'USD', 6.4, { freightPerKg: 0.32, leadDays: 42, routeRisk: 'medium', unitsPerOrder: 4000, minOrderUnits: 3000, dutyRate: 0 }),
               o('RIC-US', 'Delta Long Grain Mills', 'US', 'USD', 7.9, { freightPerKg: 0.22, leadDays: 9 })] },
    { sku: 'SAF-2G', name: 'Saffron 2 g', category: 'Spices', hs: '0910.20', kgPerUnit: 0.03, shelfPrice: 14.99, unitsPerYear: 3000, currentOffer: 'SAF-ES',
      offers: [o('SAF-ES', 'La Mancha Azafrán', 'ES', 'EUR', 5.9, { freightPerKg: 6, leadDays: 21, unitsPerOrder: 1000 })] },
    { sku: 'TEA-500', name: 'Black tea 500 g', category: 'Tea', hs: '0902.30', kgPerUnit: 0.53, shelfPrice: 9.49, unitsPerYear: 6000, currentOffer: 'TEA-IN',
      offers: [o('TEA-IN', 'Assam Leaf Traders', 'IN', 'INR', 300, { freightPerKg: 1.1, leadDays: 40, routeRisk: 'medium', unitsPerOrder: 2000 }),
               o('TEA-TR', 'Rize Tea House', 'TR', 'TRY', 165, { freightPerKg: 1.4, leadDays: 30, unitsPerOrder: 2000, newSupplier: true })] },
    { sku: 'OIL-1L', name: 'Extra virgin olive oil 1 L', category: 'Oils', hs: '1509.20', kgPerUnit: 0.95, shelfPrice: 16.99, unitsPerYear: 5000, currentOffer: 'OIL-IT',
      offers: [o('OIL-IT', 'Puglia Verde', 'IT', 'EUR', 5.8, { freightPerKg: 1.1, leadDays: 30, unitsPerOrder: 2000 }),
               o('OIL-ES', 'Jaén Oliva', 'ES', 'EUR', 5.2, { freightPerKg: 1.1, leadDays: 26, unitsPerOrder: 2000 }),
               o('OIL-US', 'Golden State Olive Co.', 'US', 'USD', 7.4, { freightPerKg: 0.35, leadDays: 8 })] },
    { sku: 'TOM-796', name: 'Whole peeled tomatoes 796 ml', category: 'Canned', hs: '2002.10', kgPerUnit: 0.85, shelfPrice: 2.79, unitsPerYear: 20000, currentOffer: 'TOM-US',
      offers: [o('TOM-US', 'Heartland Canning', 'US', 'USD', 1.4, { freightPerKg: 0.28, unitsPerOrder: 6000, leadDays: 7 }),
               o('TOM-IT', 'San Marzano Valley', 'IT', 'EUR', 1.02, { freightPerKg: 0.55, leadDays: 32, unitsPerOrder: 9000, minOrderUnits: 9000 })] },
    { sku: 'DAT-1K', name: 'Medjool dates 1 kg', category: 'Dried fruit', hs: '0804.10', kgPerUnit: 1.05, shelfPrice: 15.99, unitsPerYear: 4500, currentOffer: 'DAT-US',
      offers: [o('DAT-US', 'Coachella Date Ranch', 'US', 'USD', 7.1, { freightPerKg: 0.35 }),
               o('DAT-AE', 'Al Noor Dates', 'AE', 'USD', 6.0, { freightPerKg: 1.3, leadDays: 34, routeRisk: 'medium', unitsPerOrder: 2000 })] },
    { sku: 'HON-500', name: 'Wildflower honey 500 g', category: 'Pantry', hs: '0409.00', kgPerUnit: 0.6, shelfPrice: 8.99, unitsPerYear: 5000, currentOffer: 'HON-US',
      offers: [o('HON-US', 'Prairie Gold Apiaries', 'US', 'USD', 3.6, { freightPerKg: 0.35 }),
               o('HON-CA', 'Fraser Valley Honey Co.', 'CA', 'CAD', 5.6, { freightPerKg: 0.15, leadDays: 3, brokeragePerOrder: 0, treatment: 'Domestic' })] },
    { sku: 'PMO-500', name: 'Pomegranate molasses 500 ml', category: 'Pantry', hs: '2008.99', kgPerUnit: 0.7, shelfPrice: 7.49, unitsPerYear: 3500, currentOffer: 'PMO-TR',
      offers: [o('PMO-TR', 'Ege Nar Foods', 'TR', 'TRY', 92, { dutyRate: 0.06, freightPerKg: 1.2, leadDays: 30, unitsPerOrder: 2000 })] },
    { sku: 'LOK-350', name: 'Turkish delight 350 g', category: 'Sweets', hs: '1704.90', kgPerUnit: 0.38, shelfPrice: 8.99, unitsPerYear: 2500, currentOffer: 'LOK-TR',
      offers: [o('LOK-TR', 'Bosphorus Sweets', 'TR', 'TRY', 110, { dutyRate: 0.095, freightPerKg: 1.3, leadDays: 30, unitsPerOrder: 1200 })] },
    { sku: 'CAS-400', name: 'Cashews 400 g', category: 'Nuts', hs: '0801.32', kgPerUnit: 0.42, shelfPrice: 10.49, unitsPerYear: 6000, currentOffer: 'CAS-VN',
      offers: [o('CAS-VN', 'Mekong Kernel Co.', 'VN', 'USD', 3.8, { freightPerKg: 1.6, leadDays: 45, routeRisk: 'medium', unitsPerOrder: 3000 }),
               o('CAS-IN', 'Kerala Cashew Works', 'IN', 'USD', 3.55, { freightPerKg: 1.5, leadDays: 40, routeRisk: 'medium', unitsPerOrder: 3000, dutyRate: 0.025 })] },
    { sku: 'JUI-1L', name: 'Mango juice 1 L', category: 'Drinks', hs: '2009.89', kgPerUnit: 1.08, shelfPrice: 3.99, unitsPerYear: 9000, currentOffer: 'JUI-US',
      offers: [o('JUI-US', 'Sunbelt Beverages', 'US', 'USD', 1.45, { freightPerKg: 0.28, unitsPerOrder: 5000, leadDays: 7 }),
               o('JUI-IN', 'Alphonso Gold Exports', 'IN', 'USD', 0.98, { dutyRate: 0.085, freightPerKg: 0.45, leadDays: 42, routeRisk: 'medium', unitsPerOrder: 8000, minOrderUnits: 8000 })] },
  ];

  const PRESETS = [
    { key: 'today', label: 'Today', sc: {} },
    { key: 'us25', label: '25% counter-tariff on US goods', sc: { surtax: { US: 25 } } },
    { key: 'cad7', label: 'CAD falls 7%', sc: { fxShockPct: 7 } },
    { key: 'freight', label: 'Port disruption: freight +35%', sc: { freightPct: 35 } },
    { key: 'india', label: 'India–Canada deal: 0% duty on Indian goods', sc: { indiaDeal: true } },
    { key: 'worst', label: 'Bad year: US 25% + CAD −7% + freight +35%', sc: { surtax: { US: 25 }, fxShockPct: 7, freightPct: 35 } },
  ];

  const SAMPLE_INVOICE = `description,qty,unit_price,currency,origin
Roasted salted pistachios in shell 400g,1500,5.10,USD,US
Shelled pistachio kernels green 1kg,200,21.50,USD,TR
Medjool dates premium 1kg,800,7.10,USD,US
Extra virgin olive oil 1L tin,1000,5.80,EUR,IT
Dried black lime whole 200g,600,2.20,USD,AE
Canned whole peeled tomatoes 796ml,6000,1.40,USD,US`;

  const api = { FX_FALLBACK, COMPANY, PRODUCTS, PRESETS, SAMPLE_INVOICE, catalog: { products: PRODUCTS } };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.TariffData = api;
})(typeof window !== 'undefined' ? window : globalThis);
