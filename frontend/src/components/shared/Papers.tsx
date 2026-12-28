/** Three sheets of notes and the highlighter that has just crossed the top one. */
export default function Papers() {
  return (
    <svg className="papers" viewBox="0 0 300 220" aria-hidden="true">
      <g className="sheet sheet-3">
        <path className="shade" d="M150 34l112 20-26 148-112-20z" />
        <path className="blue" d="M146 28l112 20-26 148-112-20z" />
      </g>
      <g className="sheet sheet-2">
        <path className="shade" d="M54 46l114-13 17 149-114 13z" />
        <path className="pink" d="M50 40l114-13 17 149-114 13z" />
      </g>
      <g className="sheet">
        <path className="shade" d="M90 38h94l24 24v138H90z" />
        <path className="page" d="M84 32h94l24 24v138H84z" />
        <path className="fold" d="M178 32v24h24z" />
        <path className="rule" d="M104 32v162" />
        <path className="mark" d="M114 84h68" />
        <path className="ink" d="M116 64h44M116 84h64M116 104h70M116 124h58M116 144h68M116 164h38" />
      </g>
      <g className="pen">
        <path className="shade" d="M196 92l12-10 76 80-20 20-76-80z" />
        <path className="nib" d="M182 84l8-8 12 4-14 14z" />
        <path className="collar" d="M190 94l14-14 12 8-18 18z" />
        <path className="barrel" d="M198 106l18-18 66 68a6 6 0 0 1 0 8l-10 10a6 6 0 0 1-8 0z" />
        <path className="shine" d="M212 98l62 64" />
      </g>
    </svg>
  )
}
