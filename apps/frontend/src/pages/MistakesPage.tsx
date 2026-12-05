import { StudentLayout } from '../components/student/StudentLayout';
import { MistakeNotebook } from '../components/student/MistakeNotebook';

/** /mistakes: the mistake notebook on its own page (also a tab on the analytics page). */
export function MistakesPage() {
  return (
    <StudentLayout pageTitle="Mistake Notebook">
      <MistakeNotebook />
    </StudentLayout>
  );
}
