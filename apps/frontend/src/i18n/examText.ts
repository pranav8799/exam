/**
 * Labels for the exam and practice screens. They are always in English: in a Hindi or Marathi test only
 * the question, its options and its solution are shown in that language.
 */

const EN = {
  // Header
  timeRemaining: 'TIME REMAINING',
  submitTest: 'Submit Test',
  submit: 'Submit',
  submitting: 'Submitting...',
  fullScreen: 'Full Screen',
  exitFocus: 'Exit Focus',
  enterFullScreen: 'Enter Full Screen',
  exitFullScreen: 'Exit Full Screen',
  // Footer
  review: 'Review',
  openPalette: 'Open Question Palette',
  clear: 'Clear',
  clearResponse: 'Clear Response',
  mark: 'Mark',
  marked: 'Marked',
  markForReview: 'Mark for Review',
  submitAndShow: 'Submit & Show',
  solutionShown: 'Solution ✓',
  prev: 'Prev',
  next: 'Next',
  finish: 'Finish',
  // Confidence
  howSure: 'How sure?',
  howSureLong: 'How sure are you about this answer?',
  selectOptionFirst: 'Select an option first',
  sure: 'Sure',
  fiftyFifty: '50-50',
  guess: 'Guess',
  // Palette
  questionReview: 'Question Review',
  questions: 'Questions',
  answered: 'Answered',
  filterAll: 'All',
  filterUnanswered: 'Unans.',
  submitAndShowSolution: 'Submit & Show Solution',
  solutionRevealed: '✓ Solution Revealed',
  closePalette: 'Close question palette',
  hidePalette: 'Hide question review',
  showPalette: 'Show question review',
  finishAndView: 'Finish & View Diagnosis',
  // Submit dialog
  submitConfirmTitle: 'Submit Test Confirmation',
  submitConfirmBody: 'Are you sure you want to finish and submit your exam?',
  forReview: 'Review',
  left: 'Left',
  resumeTest: 'Resume Test',
  confirmSubmit: 'Confirm Submit',
  // Question card
  questionNumberOf: 'QUESTION {n} OF {total}',
  questionNumber: 'QUESTION {n}',
  EASY: 'EASY',
  MEDIUM: 'MEDIUM',
  HARD: 'HARD',
  loadingSolution: 'Loading solution...',
  showSolution: 'Show Solution',
  hideSolution: 'Hide Solution',
  bookmarkQuestion: 'Bookmark Question',
  removeBookmark: 'Remove Bookmark',
  reportProblem: 'Report a problem with this question',
  report: 'Report',
  showAnswer: 'Show Answer',
  showExplanation: 'Show Explanation',
  hideExplanation: 'Hide Explanation',
  answerShort: 'Answer',
  explanationShort: 'Explanation',
  similarQuestions: 'Similar Questions',
  notInLanguage: 'This question isn’t available in {language} yet, so it’s shown in English.',
  // Solution card
  loadingFullSolution: 'Loading solution...',
  optionIsCorrect: 'Option ({label}) is Correct',
  yourSelection: '(Your selection: Option {label})',
  detailedExplanation: 'Detailed Explanation & Reference',
  optionReasoning: 'Option-by-Option Reasoning',
  optionAnalysis: 'Option-by-Option Analysis',
  correctKey: 'Correct Key',
  distractor: 'Distractor',
  thisIsCorrect: 'This is the correct answer.',
  thisIsIncorrect: 'This option is incorrect.',
  officialAnswerKeyConfirmed: 'Official answer key confirmed from source question paper.',
  commonTraps: 'Common Exam Traps & Pitfalls',
  cognitiveSkill: 'Cognitive Skill',
  // Pages
  freePlanLeft: 'Free: {remaining} of {limit} free questions left',
  loadingQuestion: 'Loading question #{n}...',
};

export type ExamTextKey = keyof typeof EN;

/** The label for `key`; {name} placeholders are filled from vars. */
export function examText(key: ExamTextKey, vars?: Record<string, string | number>): string {
  let text: string = EN[key];
  if (vars) {
    for (const [name, value] of Object.entries(vars)) text = text.split(`{${name}}`).join(String(value));
  }
  return text;
}

export const useExamText = () => ({ t: examText });
