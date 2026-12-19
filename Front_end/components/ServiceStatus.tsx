import { useEffect, useState } from "react";
import { getBackendHealth } from "@/api/health";
import type { HealthResponse } from "@/api/health";

/*
服务状态类型
 */
type ServiceState = "loading" | "online" | "offline";

const ServiceStatus = () => {
    const [status, setStatus] = useState<ServiceState>("loading");

    const [healthData, setHealthData] = useState<HealthResponse | null>(null);

    const [error, setError] = useState<string | null>(null);

    /*
    获取后端服务状态
     */
    const checkHealth = async () => {
        setStatus("loading");
        setError(null);

        try {
            const data = await getBackendHealth();

            setHealthData(data);
            setStatus("online");
        } catch (err) {
            setStatus("offline");

            setError(
                err instanceof Error ? err.message : "Unknown error"
            );

            setHealthData(null);
        }
    };

    useEffect(() => {
        void checkHealth();
    }, []);

    return (
        <div
            style={{
                maxWidth: "500px",
                margin: "60px auto",
                padding: "30px",
                border: "1px solid #e5e7eb",
                borderRadius: "12px",
                fontFamily: "Arial, sans-serif",
            }}
        >
            <h2>ServicePilot</h2>

            <p>Backend Service Status</p>

            {status === "loading" && (
                <p>正在检查后端服务...</p>
            )}

            {status === "online" && (
                <div>
                    <p style={{ color: "green" }}>
                        ● Online
                    </p>

                    <p>服务名称：{healthData?.service}</p>

                    <p>服务状态：{healthData?.status}</p>

                    <p>{healthData?.message}</p>
                </div>
            )}

            {status === "offline" && (
                <div>
                    <p style={{ color: "red" }}>
                        ● Offline
                    </p>

                    <p>后端服务暂时不可用</p>

                    <p>{error}</p>
                </div>
            )}

            <button
                onClick={() => void checkHealth()}
                disabled={status === "loading"}
                style={{
                    marginTop: "15px",
                    padding: "8px 16px",
                    cursor: "pointer",
                }}
            >
                重新检查
            </button>
        </div>
    );
};

export default ServiceStatus;