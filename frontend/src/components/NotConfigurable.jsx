import { Info } from "lucide-react";

export function notConfigurableMessage(reason) {
  if (reason === "unreachable") {
    return "Ce maître ne répond pas sur son interface de configuration. Vérifiez qu'il est en ligne et réessayez.";
  }
  return "La configuration des ports nécessite une interface REST (IoT-Core) ou OPC UA. Ce maître n'est joignable que par le bus de terrain — utilisez son interface IoT, ou il n'est pas encore pris en charge.";
}

export default function NotConfigurable({ reason }) {
  return (
    <div className="port-empty">
      <Info size={30} aria-hidden="true" />
      <p>{notConfigurableMessage(reason)}</p>
    </div>
  );
}
