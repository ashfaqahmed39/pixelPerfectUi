import axios from 'axios'
import type { UserViewReportResponse } from '../types/report'

export async function fetchUserViewReport(jobId: string): Promise<UserViewReportResponse> {
  const response = await axios.get<UserViewReportResponse>(`/api/v1/report/${jobId}/user-view`)
  return response.data
}
