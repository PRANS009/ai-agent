import { useEffect, useRef, useState } from "react";
import api, { API_BASE_URL, formatApiError } from "./api";
import TopicForm from "./components/TopicForm";
import AgentStatus from "./components/AgentStatus";
import ReportView from "./components/ReportView";

const INITIAL_AGENTS = [
  { id: "researcher", name: "1. Researcher Agent", status: "pending" },
  { id: "analyst", name: "2. Analyst Agent", status: "pending" },
  { id: "writer", name: "3. Writer Agent", status: "pending" },
];

export default function App() {
  const [agents, setAgents] = useState(INITIAL_AGENTS);
  const [report, setReport] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const sseRef = useRef(null);

  useEffect(() => {
    return () => {
      sseRef.current?.close();
    };
  }, []);

  const startResearch = async (topic) => {
    sseRef.current?.close();
    sseRef.current = null;

    setLoading(true);
    setReport("");
    setError("");
    setAgents(INITIAL_AGENTS);

    try {
      const { data } = await api.post("/api/research", { topic });
      if (!data?.job_id) {
        throw new Error("Backend did not return a research job ID.");
      }

      const sse = new EventSource(`${API_BASE_URL}/api/research/${encodeURIComponent(data.job_id)}/stream`);
      sseRef.current = sse;
      let streamFinished = false;

      const closeStream = () => {
        streamFinished = true;
        sse.close();
        if (sseRef.current === sse) {
          sseRef.current = null;
        }
      };

      sse.addEventListener("agent_update", (e) => {
        try {
          const update = JSON.parse(e.data);
          setAgents((prev) =>
            prev.map((a) => (a.id === update.id ? { ...a, status: update.status } : a))
          );
        } catch {
          // Ignore malformed progress events.
        }
      });

      sse.addEventListener("completed", (e) => {
        try {
          const payload = JSON.parse(e.data);
          setReport(payload.report || "");
        } catch {
          setError("Received an invalid report payload from the backend.");
        } finally {
          setLoading(false);
          closeStream();
        }
      });

      sse.addEventListener("error_event", (e) => {
        let message = "Research failed. Check the backend logs.";
        try {
          const payload = JSON.parse(e.data);
          message = payload.message || message;
        } catch {
          // Keep default error message if payload is not JSON.
        }
        setError(message);
        setLoading(false);
        closeStream();
      });

      sse.onerror = () => {
        if (streamFinished) return;
        setError("Lost connection to the backend while generating the report.");
        setLoading(false);
        closeStream();
      };
    } catch (e) {
      setError(formatApiError(e));
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 p-6">
      <div className="max-w-5xl mx-auto space-y-6">
        <h1 className="text-2xl font-bold text-slate-900">AI Research Assistant</h1>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="space-y-6">
            <TopicForm onSubmit={startResearch} loading={loading} />
            <AgentStatus agents={agents} />
          </div>
          <div className="md:col-span-2">
            <ReportView report={report} loading={loading} />
            {error && (
              <p role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                {error}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
