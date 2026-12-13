/**
 * Integration boundary for a real VPN control panel. The current implementation
 * intentionally does not provision fake accounts or return sample configs.
 * Implement this interface with the provider's authenticated API, then inject it
 * into an order fulfillment worker after payment confirmation.
 */
export type ProvisionInput = { userId: string; planSlug: string; expiresAt: Date };
export type ProvisionedService = { externalId: string; expiresAt: Date; trafficLimitBytes?: number };
export interface VpnPanelAdapter {
  createUser(input: ProvisionInput): Promise<{ externalUserId: string }>;
  createService(input: ProvisionInput & { externalUserId: string }): Promise<ProvisionedService>;
  renewService(externalId: string, days: number): Promise<{ expiresAt: Date }>;
  disableService(externalId: string): Promise<void>;
  getUsage(externalId: string): Promise<{ usedBytes: number; limitBytes?: number; expiresAt: Date }>;
  getConfig(externalId: string): Promise<string>;
}
export class VpnPanelNotConfiguredError extends Error {
  constructor() { super('اتصال به پنل VPN پیکربندی نشده است؛ تحویل خودکار غیرفعال است.'); this.name = 'VpnPanelNotConfiguredError'; }
}
export class UnconfiguredVpnPanel implements VpnPanelAdapter {
  async createUser(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
  async createService(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
  async renewService(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
  async disableService(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
  async getUsage(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
  async getConfig(): Promise<never> { throw new VpnPanelNotConfiguredError(); }
}
