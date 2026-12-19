
export interface HealthResponse {
    status: string;
    service: string;
    message?: string;
}

export const getBackendHealth = async (): Promise<HealthResponse> => {
    const response = await fetch("/api/health");

    if (!response.ok) {
        throw new Error(`Backend request failed: ${response.status}`);
    }

    const data: HealthResponse = await response.json();

    return data;
};