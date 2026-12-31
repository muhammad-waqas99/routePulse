import apiClient from "./client";
import type { OperationsData } from "../types/operations";

export async function getOperationsOverview(): Promise<OperationsData> {
  const response = await apiClient.get<OperationsData>("/operations/overview");
  return response.data;
}
