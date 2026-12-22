export default function FieldErrors({ errors }) {
  if (!errors || errors.length === 0) return null
  return (
    <ul className="errorlist">
      {errors.map((e) => (
        <li key={e}>{e}</li>
      ))}
    </ul>
  )
}