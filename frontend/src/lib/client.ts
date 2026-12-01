import { api, ApiError, isDemoActive, setDemoActive, STATIC_DEMO_ENABLED } from './api';
import { demo } from './demo';

export async function connect(): Promise<{ online: boolean; mode: string; message?: string }> {
  try {
    let health;
    try { health = await api.health(); }
    catch (error) {
      if (!STATIC_DEMO_ENABLED || (error instanceof ApiError && error.status >= 500)) throw error;
      health = await demo.health();
    }
    const staticDemo = health.mode === 'demo' && health.version === 'static-demo';
    setDemoActive(staticDemo);
    return { online: !staticDemo, mode: health.mode || 'unknown', message: health.status };
  } catch (error) {
    setDemoActive(STATIC_DEMO_ENABLED);
    return { online: false, mode: STATIC_DEMO_ENABLED ? 'demo' : 'unknown', message: error instanceof Error ? error.message : '无法连接后端' };
  }
}

export const client = {
  store: () => isDemoActive() ? demo.store() : api.store(),
  stores: () => isDemoActive() ? demo.stores() : api.stores(),
  knowledge: (draft = false) => isDemoActive() ? demo.knowledge(draft) : api.knowledge(draft),
  createKnowledge: (data: Parameters<typeof api.createKnowledge>[0]) => isDemoActive() ? demo.createKnowledge(data) : api.createKnowledge(data),
  updateKnowledge: (id: Parameters<typeof api.updateKnowledge>[0], data: Parameters<typeof api.updateKnowledge>[1]) => isDemoActive() ? demo.updateKnowledge(id, data) : api.updateKnowledge(id, data),
  publish: () => isDemoActive() ? demo.publish() : api.publish(),
  exportKnowledge: () => isDemoActive() ? demo.exportKnowledge() : api.exportKnowledge(),
  chat: (message: string, sessionId: string) => isDemoActive() ? demo.chat(message, sessionId) : api.chat(message, sessionId),
  conversations: () => isDemoActive() ? demo.conversations() : api.conversations(),
  corrections: () => isDemoActive() ? demo.corrections() : api.corrections(),
  correctConversation: (id: Parameters<typeof api.correctConversation>[0], correction: string) => isDemoActive() ? demo.correctConversation(id, correction) : api.correctConversation(id, correction),
  approveCorrection: (id: Parameters<typeof api.approveCorrection>[0]) => isDemoActive() ? demo.approveCorrection(id) : api.approveCorrection(id),
  brief: () => isDemoActive() ? demo.brief() : api.brief(),
  privacy: () => isDemoActive() ? demo.privacy() : api.privacy(),
  deleteData: (sessionId: string) => isDemoActive() ? demo.deleteData(sessionId) : api.deleteData(sessionId),
  knowledgeHealth: () => isDemoActive() ? demo.knowledgeHealth() : api.knowledgeHealth(),
  businessTemplate: () => isDemoActive() ? demo.businessTemplate() : api.businessTemplate(),
  businessImport: (file: File) => isDemoActive() ? demo.businessImport(file) : api.businessImport(file),
  businessInsights: (question: string) => isDemoActive() ? demo.businessInsights(question) : api.businessInsights(question),
  impactEstimate: (assumptions: Parameters<typeof api.impactEstimate>[0]) => isDemoActive() ? demo.impactEstimate({ daily_questions: Number(assumptions.daily_questions) || 0, minutes_per_question: Number(assumptions.minutes_per_question) || 0, automation_rate: Number(assumptions.automation_rate) || 0, review_minutes: Number(assumptions.review_minutes) || 0, working_days: Number(assumptions.working_days) || 0 }) : api.impactEstimate(assumptions),
};
