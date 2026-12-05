import type {
  AppSettings,
  BarcodeLookupResponse,
  ClientPrediction,
  ExpiryScanResponse,
  GroceryItem,
  GroceryItemCreatePayload,
  NotificationItem,
  SettingsUpdatePayload,
  ShelfLifeSearchResponse,
  StorageInstructionSuggestion,
  StorageLocation,
  VisionDetectResponse,
} from './types';

const API_BASE = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers ?? {}),
    },
    ...options,
  });

  if (!res.ok) {
    let errMsg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) {
        errMsg =
          typeof body.detail === 'string'
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(errMsg);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  listItems(params?: {
    include_consumed?: boolean;
    status_filter?: string;
    category?: string;
    search?: string;
  }): Promise<GroceryItem[]> {
    const qs = new URLSearchParams();
    if (params?.include_consumed) qs.set('include_consumed', 'true');
    if (params?.status_filter && params.status_filter !== 'all') {
      qs.set('status_filter', params.status_filter);
    }
    if (params?.category && params.category !== 'All') {
      qs.set('category', params.category);
    }
    if (params?.search) qs.set('search', params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<GroceryItem[]>(`/items${suffix}`);
  },

  createItem(payload: GroceryItemCreatePayload): Promise<GroceryItem> {
    return request<GroceryItem>('/items', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  updateItem(
    id: number,
    payload: Partial<GroceryItemCreatePayload> & { is_consumed?: boolean }
  ): Promise<GroceryItem> {
    return request<GroceryItem>(`/items/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  deleteItem(id: number): Promise<void> {
    return request<void>(`/items/${id}`, { method: 'DELETE' });
  },

  lookupBarcodeOrQr(code: string): Promise<BarcodeLookupResponse> {
    return request<BarcodeLookupResponse>(
      `/barcode/${encodeURIComponent(code)}`
    );
  },

  scanExpiryDate(
    imageBase64: string | null,
    clientOcrText: string | null
  ): Promise<ExpiryScanResponse> {
    return request<ExpiryScanResponse>('/ocr/expiry-date', {
      method: 'POST',
      body: JSON.stringify({
        image_base64: imageBase64,
        client_ocr_text: clientOcrText,
      }),
    });
  },

  suggestStorageInstructions(
    name: string,
    category: string,
    storage?: StorageLocation,
    brand?: string
  ): Promise<StorageInstructionSuggestion> {
    const qs = new URLSearchParams({ name, category });
    if (storage) qs.set('storage', storage);
    if (brand && brand.trim()) qs.set('brand', brand.trim());
    return request<StorageInstructionSuggestion>(
      `/storage-instructions/suggest?${qs.toString()}`
    );
  },

  detectUnbranded(
    imageBase64: string | null,
    clientPredictions: ClientPrediction[]
  ): Promise<VisionDetectResponse> {
    return request<VisionDetectResponse>('/vision/detect', {
      method: 'POST',
      body: JSON.stringify({
        image_base64: imageBase64,
        client_predictions: clientPredictions,
      }),
    });
  },

  searchShelfLife(
    query: string,
    storage?: StorageLocation
  ): Promise<ShelfLifeSearchResponse> {
    const qs = new URLSearchParams({ q: query });
    if (storage) qs.set('storage', storage);
    return request<ShelfLifeSearchResponse>(
      `/shelf-life/search?${qs.toString()}`
    );
  },

  listCategories(): Promise<string[]> {
    return request<string[]>('/shelf-life/categories');
  },

  listNotifications(unreadOnly = false): Promise<NotificationItem[]> {
    return request<NotificationItem[]>(
      `/notifications?unread_only=${unreadOnly ? 'true' : 'false'}`
    );
  },

  markNotificationRead(id: number): Promise<NotificationItem> {
    return request<NotificationItem>(`/notifications/${id}/read`, {
      method: 'POST',
    });
  },

  markAllNotificationsRead(): Promise<{ status: string }> {
    return request<{ status: string }>('/notifications/read-all', {
      method: 'POST',
    });
  },

  getSettings(): Promise<AppSettings> {
    return request<AppSettings>('/settings');
  },

  updateSettings(payload: SettingsUpdatePayload): Promise<AppSettings> {
    return request<AppSettings>('/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  sendTestEmail(): Promise<{ status: string; message: string }> {
    return request<{ status: string; message: string }>(
      '/settings/test-email',
      { method: 'POST' }
    );
  },
};
